"""Prototype trial layout engine: zone priority scores, block selection, strip allocation and limitations."""
import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import geometry_mask, shapes
from shapely import affinity
from shapely.geometry import LineString, box, mapping, shape
from shapely.ops import transform, unary_union

sys.path.insert(0, str(Path(__file__).parent))
from field_io import read_kmz_polygon  # noqa: E402

# All thresholds in one place; origin noted. Pending validation with an agronomist.
CFG = {
    "headland_m": 20,            # ~2 planter widths of headland excluded (OFN guide p.11)
    "flow_delay_m": 15,          # first ~50 ft of each pass removed (OFN guide p.34)
    "min_net_length_m": 150,     # CLAUDE.md default 150-200 m net
    "min_harvest_margin_m": 1.0,  # margin each side when header does not fill the strip exactly
    "exclusion_buffer_m": 10,
    "min_blocks": 3,             # CLAUDE.md blocking rule
    "recommended_reps": 4,       # OFN guide p.10-11
    "max_treatments_simple": 3,  # OFN guide p.11
    "wide_strip_m": 30,
    "imbalance_warn": 0.05,
    "block_score_warn": 50,
    "p_bray_response_ppm": 15,   # below this a P response is likely in pampean grain crops; validate per crop
    "p_bray_no_response_ppm": 25,
    "nutrient_equivalence_tol": 0.05,
    "n_nitratos_response_ppm": 10,   # 0-20 cm; rough pampean reference, validate with agronomist
    "n_nitratos_no_response_ppm": 25,
    "max_strip_m": 60,
    "ponding_min_depth_m": 0.03,     # FABDEM 30 m smoothed: shallow closed depressions are the signal
    "ponding_buffer_px": 2,          # 30 m DEM is imprecise: widen depressions by ~20 m
    "ponding_block_warn": 0.02,
    "product_n_negligible": 0.05,    # product N below 5% of the urea it claims to replace
    "management_gap_days": 7,        # NDVI peak gap between management groups worth asking about
}

# Pixel priority per trial objective. "general": products tested across the field (fungicide, inoculant,
# hybrid); prefers stable, representative areas. "por_ambiente": rate trials (N, P, density) whose answer
# depends on the environment; same pixel score but block selection must cover productivity zones.
PROFILES = {
    "general": {"w_stability": 0.5, "w_repr": 0.3, "w_repr_dry": 0.2, "cover_zones": False},
    "por_ambiente": {"w_stability": 0.5, "w_repr": 0.3, "w_repr_dry": 0.2, "cover_zones": True},
    # Product comparison of P sources (e.g. MAP vs new P fertilizer): a difference between products only shows
    # where P limits yield, so low P Bray areas get priority when soil data exists.
    "fertilizacion_p": {"w_stability": 0.35, "w_repr": 0.2, "w_repr_dry": 0.15, "w_soil": 0.3, "cover_zones": False,
                        "soil_var": ("P_Bray_ppm", "p_bray_response_ppm", "p_bray_no_response_ppm")},
    # N strategies (rate, source, replacement products): response depends on environment and on soil nitrate,
    # so blocks must cover productivity zones and low-nitrate areas get priority when soil data exists.
    "fertilizacion_n": {"w_stability": 0.35, "w_repr": 0.2, "w_repr_dry": 0.15, "w_soil": 0.3, "cover_zones": True,
                        "soil_var": ("N_nitratos_ppm", "n_nitratos_response_ppm", "n_nitratos_no_response_ppm")},
}
ZONE_NAMES = {0: "baja", 1: "media", 2: "alta"}


def ramp(v, good, bad):
    return float(np.clip(1 - (v - good) / (bad - good), 0, 1))


def is_multiple(w, unit):
    r = w / unit
    return abs(r - round(r)) < 0.01 and round(r) >= 1


def strip_width(machines, header_w, margin):
    """Smallest strip every treatment machine can apply (full passes, or section control) that holds at least
    one full harvest pass. Broadcast spreaders need 2+ passes: single-pass edges get uneven rates (OFN p.26)."""
    cands = sorted({round(k * u, 2) for m in machines for u in [m["ancho_m"], m.get("seccion_m") or m["ancho_m"]]
                    for k in range(1, 13) if k * u <= CFG["max_strip_m"]})
    for w in cands:
        how = {}
        for m in machines:
            min_passes = 2 if m.get("voleo") else 1
            if is_multiple(w, m["ancho_m"]) and round(w / m["ancho_m"]) >= min_passes:
                how[m["nombre"]] = f"{round(w / m['ancho_m'])} pasada(s) completas"
            elif m.get("seccion_m") and not m.get("voleo") and is_multiple(w, m["seccion_m"]):
                how[m["nombre"]] = f"cortando secciones: {round(w / m['seccion_m'])} secciones de {m['seccion_m']} m"
        if len(how) < len(machines):
            continue
        if is_multiple(w, header_w):
            return {"width": w, "passes": int(round(w / header_w)), "margin": 0.0, "como_aplica": how}
        passes = math.floor((w - 2 * margin) / header_w)
        if passes >= 1:
            return {"width": w, "passes": passes, "margin": (w - passes * header_w) / 2, "como_aplica": how}
    return None


def trial_machines(trial):
    if "maquinas_tratamiento" in trial:
        return trial["maquinas_tratamiento"]
    return [{"nombre": "aplicación", "ancho_m": trial["ancho_aplicacion_m"], "voleo": trial.get("metodo_aplicacion") == "voleo"}]


def load_layers(path):
    with rasterio.open(path) as s:
        return {d: s.read(i + 1) for i, d in enumerate(s.descriptions)}, s.profile


def ponding_layer(d, prof_r, inside):
    """Closed depressions from FABDEM (priority-flood fill depth), resampled to the zoning grid."""
    from rasterio.warp import Resampling, reproject
    from scipy import ndimage
    from terrain import priority_flood
    dem = np.full(inside.shape, np.nan)
    with rasterio.open(d / "fabdem_y_pendiente.tif") as s:
        reproject(rasterio.band(s, 1), dem, dst_transform=prof_r["transform"], dst_crs=prof_r["crs"],
                  resampling=Resampling.bilinear)
    dem = ndimage.gaussian_filter(np.nan_to_num(dem, nan=np.nanmax(dem)), 1.5)
    depth = priority_flood(dem) - dem
    low = ndimage.binary_dilation(depth >= CFG["ponding_min_depth_m"], iterations=CFG["ponding_buffer_px"]) & inside
    return np.where(inside, depth, np.nan), low


def pixel_priority(L, prof, soil):
    stab = 1 - np.clip(L["z_desvio"] / 1.0, 0, 1)
    rep = 1 - np.clip(np.abs(L["z_medio"]) / 1.5, 0, 1)
    rep_dry = 1 - np.clip(np.abs(L["z_secos"]) / 1.5, 0, 1)
    w = {k: prof.get(k, 0) for k in ["w_stability", "w_repr", "w_repr_dry", "w_soil"]}
    var = prof.get("soil_var")
    if w["w_soil"] and (var is None or var[0] not in soil):
        w["w_soil"] = 0
    total = sum(w.values())
    out = w["w_stability"] * stab + w["w_repr"] * rep + w["w_repr_dry"] * rep_dry
    if w["w_soil"]:
        name, resp, no_resp = var[0], CFG[var[1]], CFG[var[2]]
        likely = np.clip((no_resp - soil[name]) / (no_resp - resp), 0, 1)
        out = out + w["w_soil"] * np.nan_to_num(likely, nan=0.5)
    # Closed depressions pond after heavy rain: avoid them unless the trial is about them
    return out / total * (1 - 0.8 * L["bajo"])


def balanced_orders(n_trt, n_blocks, rng):
    """Cyclic rotations of a random order: each treatment takes each position as evenly as possible."""
    base = rng.permutation(n_trt)
    orders = [list(np.roll(base, k % n_trt)) for k in range(n_blocks)]
    rng.shuffle(orders)
    return orders


def raster_polys(mask_arr, profile):
    return [shape(g) for g, v in shapes(mask_arr.astype("uint8"), mask=mask_arr, transform=profile["transform"]) if v]


def intervals_on_line(line, poly):
    inter = line.intersection(poly)
    parts = getattr(inter, "geoms", [inter])
    return [(min(p.coords[0][0], p.coords[-1][0]), max(p.coords[0][0], p.coords[-1][0]))
            for p in parts if not p.is_empty and p.length > 0]


def intersect_intervals(a, b):
    out = []
    for s1, e1 in a:
        for s2, e2 in b:
            s, e = max(s1, s2), min(e1, e2)
            if e > s:
                out.append((s, e))
    return out


def zone_table(L, prio, px_ha):
    rows = []
    inside = L["dentro"] == 1
    excl = L["exclusion"] == 1
    for g in sorted(np.unique(L["manejo"][np.isfinite(L["manejo"])]).astype(int)):
        for z, zn in ZONE_NAMES.items():
            m = inside & ~excl & (L["manejo"] == g) & (L["zona"] == z)
            if m.sum() * px_ha < 1:
                continue
            rows.append({"zona": f"{zn} / manejo {g}", "ha": round(m.sum() * px_ha, 1),
                         "score_prioridad": round(100 * float(np.nanmean(prio[m])), 0),
                         "z_medio": round(float(np.nanmean(L["z_medio"][m])), 2),
                         "inestabilidad": round(float(np.nanmean(L["z_desvio"][m])), 2),
                         "z_secos": round(float(np.nanmean(L["z_secos"][m])), 2)})
    rows.append({"zona": "exclusiones", "ha": round((inside & excl).sum() * px_ha, 1), "score_prioridad": 0})
    return sorted(rows, key=lambda r: -r["score_prioridad"])


def candidate_blocks(field_u, core_u, theta, n_trt, width, L, prof_r, prio):
    center = field_u.centroid
    core_r = affinity.rotate(core_u, -theta, origin=center)
    minx, miny, maxx, maxy = affinity.rotate(field_u, -theta, origin=center).bounds
    cands = []
    for y0 in np.arange(miny, maxy - n_trt * width, width / 2):
        common = [(minx - 1, maxx + 1)]
        for i in range(n_trt):
            for y in (y0 + i * width + 0.5, y0 + (i + 0.5) * width, y0 + (i + 1) * width - 0.5):
                common = intersect_intervals(common, intervals_on_line(LineString([(minx - 1, y), (maxx + 1, y)]), core_r))
        if not common:
            continue
        s, e = max(common, key=lambda t: t[1] - t[0])
        net = (e - s) - 2 * CFG["flow_delay_m"]
        if net < CFG["min_net_length_m"]:
            continue
        strips = [affinity.rotate(box(s, y0 + i * width, e, y0 + (i + 1) * width), theta, origin=center)
                  for i in range(n_trt)]
        cands.append({"y0": float(y0), "length_m": e - s, "net_m": net, "strips": strips,
                      **block_metrics(strips, L, prof_r, prio)})
    return cands


def block_metrics(strips, L, prof_r, prio):
    shp = L["z_medio"].shape
    means, means_dry, sds, g1, pr, zones, low = [], [], [], [], [], [], []
    for st in strips:
        m = ~geometry_mask([mapping(st)], shp, prof_r["transform"]) & np.isfinite(L["z_medio"])
        low.append(np.mean(L["bajo"][m]))
        means.append(np.nanmean(L["z_medio"][m]))
        means_dry.append(np.nanmean(L["z_secos"][m]))
        sds.append(np.nanstd(L["z_medio"][m]))
        g1.append(np.nanmean(L["manejo"][m] == 1))
        pr.append(np.nanmean(prio[m]))
        zones.extend(L["zona"][m][np.isfinite(L["zona"][m])].astype(int).tolist())
    bias, bias_dry = float(np.std(means)), float(np.std(means_dry))
    noise, imb = float(np.mean(sds)), float(np.ptp(g1))
    priority = float(np.mean(pr))
    frac_low = float(np.mean(low))
    score = 100 * (0.3 * ramp(bias, 0.05, 0.4) + 0.2 * ramp(bias_dry, 0.05, 0.5) + 0.1 * ramp(noise, 0.3, 1.0)
                   + 0.15 * ramp(imb, 0.02, 0.3) + 0.15 * priority + 0.1 * ramp(frac_low, 0.0, 0.2))
    zone = int(np.bincount(zones).argmax()) if zones else -1
    return {"bias_hist": bias, "bias_secos": bias_dry, "ruido": noise, "desbalance_manejo": imb,
            "prioridad": priority, "score": score, "zona": zone, "manejo_g1": float(np.mean(g1)), "frac_bajo": frac_low}


def select_blocks(cands, n_blocks, n_trt, width, cover_zones):
    chosen = []

    def free(c):
        return all(abs(c["y0"] - o["y0"]) >= n_trt * width for o in chosen)

    ranked = sorted(cands, key=lambda c: -c["score"])
    if cover_zones:
        for z in ZONE_NAMES:
            best = next((c for c in ranked if c["zona"] == z and free(c)), None)
            if best and len(chosen) < n_blocks:
                chosen.append(best)
    for c in ranked:
        if len(chosen) >= n_blocks:
            break
        if free(c):
            chosen.append(c)
    return sorted(chosen, key=lambda c: c["y0"])


def design(field_u, core_u, theta, trial, sw, L, prof_r, prio):
    width = sw["width"]
    n_trt = len(trial["tratamientos"])
    cands = candidate_blocks(field_u, core_u, theta, n_trt, width, L, prof_r, prio)
    blocks = select_blocks(cands, trial["repeticiones"], n_trt, width, PROFILES[trial["objetivo"]]["cover_zones"])
    return {"theta": theta, "width": width, "passes": sw["passes"], "margin": sw["margin"], "como_aplica": sw["como_aplica"],
            "candidates": cands, "blocks": blocks}


def limitations_and_questions(trial, res, L, px_ha, field_ha, excl_ha, summary):
    lim, q = [], []
    n_trt, reps, nb = len(trial["tratamientos"]), trial["repeticiones"], len(res["blocks"])
    if nb < CFG["min_blocks"]:
        lim.append({"nivel": "bloquea", "codigo": "bloques-insuficientes", "mensaje": f"Solo entran {nb} bloques válidos; el mínimo es {CFG['min_blocks']}.",
                    "opciones": ["Cambiar la orientación de las franjas", "Reducir tratamientos",
                                 f"Aceptar franjas más cortas (hoy mínimo neto {CFG['min_net_length_m']} m)"]})
    elif nb < reps:
        lim.append({"nivel": "advierte", "codigo": "repeticiones-reducidas", "mensaje": f"Pediste {reps} repeticiones y entran {nb}."})
    if reps < CFG["recommended_reps"]:
        lim.append({"nivel": "advierte", "codigo": "pocas-repeticiones", "mensaje": f"Con {reps} repeticiones el ensayo detecta solo diferencias grandes; se recomiendan {CFG['recommended_reps']} o más."})
    if n_trt > CFG["max_treatments_simple"]:
        lim.append({"nivel": "advierte", "codigo": "muchos-tratamientos", "mensaje": f"{n_trt} tratamientos con máquinas anchas reducen repeticiones; se recomiendan 2 o 3."})
    if res["width"] > CFG["wide_strip_m"]:
        lim.append({"nivel": "advierte", "codigo": "franja-ancha", "mensaje": f"La franja mide {res['width']:.1f} m por el ancho de la máquina de aplicación; "
                    f"se cosechan {res['passes']} pasadas centrales de {trial['ancho_cabezal_m']} m y se descartan {res['margin']:.1f} m por lado."})
    elif res["margin"] > 0:
        lim.append({"nivel": "info", "codigo": "cabezal-no-llena-franja", "mensaje": f"El cabezal no llena la franja: cosechar {res['passes']} pasadas centradas, descartando {res['margin']:.1f} m por lado."})
    for i, b in enumerate(res["blocks"], 1):
        if b["frac_bajo"] > CFG["ponding_block_warn"]:
            lim.append({"nivel": "advierte", "codigo": "bloque-en-bajo", "mensaje": f"Bloque {i}: {b['frac_bajo']:.0%} de su superficie está en un bajo sin salida, que puede anegarse con lluvias fuertes."})
        if b["score"] < CFG["block_score_warn"]:
            lim.append({"nivel": "advierte", "codigo": "bloque-baja-calidad", "mensaje": f"Bloque {i}: calidad {b['score']:.0f}/100, las franjas difieren en su historial de NDVI."})
        if b["desbalance_manejo"] > CFG["imbalance_warn"]:
            lim.append({"nivel": "advierte", "codigo": "bloque-desbalance-manejo", "mensaje": f"Bloque {i}: sus franjas no tienen la misma proporción de las dos zonas de manejo de la última campaña ({b['desbalance_manejo']:.0%} de diferencia)."})
    spanning = [i for i, b in enumerate(res["blocks"], 1) if 0.1 < b["manejo_g1"] < 0.9]
    groups = {round(b["manejo_g1"]) for b in res["blocks"]}
    if spanning:
        lim.append({"nivel": "info", "codigo": "franjas-cruzan-manejo", "mensaje": f"Las franjas de los bloques {spanning} cruzan las dos zonas de manejo en la misma proporción: no sesga la comparación, pero el análisis va a separar la respuesta por zona."})
    elif len(groups) > 1:
        lim.append({"nivel": "info", "codigo": "bloques-por-zona-manejo", "mensaje": "Hay bloques en cada zona de manejo y cada bloque queda de un solo lado: el efecto bloque absorbe esa diferencia."})
    if excl_ha > 0:
        lim.append({"nivel": "info", "codigo": "exclusiones", "mensaje": f"Se dejaron afuera {excl_ha:.1f} ha de manchas con comportamiento distinto al lote."})
    patches = summary.get("exclusiones", [])
    if patches:
        where = ", ".join(f"{p['ha']} ha al {p['posicion']}" for p in sorted(patches, key=lambda p: -p["ha"]))
        q.append(f"Detectamos {excl_ha:.1f} ha de manchas que no siguen la curva del lote ({where}). ¿Son bajos, lagunas, un monte, el casco o algo más?")
    groups = summary.get("grupos_manejo", [])
    if len(groups) == 2 and summary.get("diferencia_pico_dias", 0) >= CFG["management_gap_days"]:
        late, early = sorted(groups, key=lambda g: g["pico_ndvi"], reverse=True)
        q.append(f"En la última campaña la zona {late['posicion']} ({late['ha']} ha) llegó a su pico de NDVI {summary['diferencia_pico_dias']} días después que la zona {early['posicion']}. ¿Sembraste en fechas distintas o con cultivos distintos?")
    q.append(f"Las franjas quedaron orientadas a {res['theta']:.0f}° respecto del este. ¿Es la dirección en la que sembrás habitualmente? ¿Hay alguna dirección que evites (vientos, pendiente, drenaje)?")
    camps = [c for c in summary.get("campanias", []) if c["ndvi_pico_medio"] is not None]
    wet_low = [c for c in camps if c["tipo"] == "humedo" and c["ndvi_pico_medio"] < np.median([x["ndvi_pico_medio"] for x in camps]) - 0.03]
    extra = f" En {wet_low[0]['campania']} el lote dio menos NDVI pese a ser un año húmedo." if wet_low else ""
    q.append(f"¿Qué cultivo hubo en cada campaña?{extra}")
    if trial["objetivo"] == "por_ambiente":
        q.append("Para una respuesta por ambiente conviene tener bloques en loma y en bajo. ¿Querés priorizar algún ambiente?")
    return lim, q


def fertilization_checks(trial, res, soil, prof_r):
    lim, q = [], []
    aporte = trial.get("aporte_P2O5_kg_ha", {})
    vals = [v for v in aporte.values() if v is not None]
    if len(vals) < len(trial["tratamientos"]):
        q.append("¿Cuántos kg de P2O5 por hectárea aporta cada tratamiento? Si no aportan lo mismo, el ensayo compara dosis y no productos.")
    elif max(vals) - min(vals) > CFG["nutrient_equivalence_tol"] * max(vals):
        lim.append({"nivel": "advierte", "codigo": "p-desigual", "mensaje": f"Los tratamientos no aportan el mismo fósforo ({aporte} kg P2O5/ha). Una diferencia de rinde puede deberse a la dosis y no al producto."})
    otros = trial.get("otros_nutrientes", {})
    con_extra = [t for t, n in otros.items() if n]
    if con_extra:
        lim.append({"nivel": "advierte", "codigo": "nutrientes-extra", "mensaje": f"{con_extra} aporta además {[otros[t] for t in con_extra]}. Se compara el paquete completo; para aislar el efecto del fósforo hay que igualar esos nutrientes en el otro tratamiento."})
    metodo = trial.get("metodo_aplicacion")
    if metodo == "voleo" and res["passes"] <= 1:
        lim.append({"nivel": "advierte", "codigo": "voleo-una-pasada", "mensaje": "Al voleo con fertilizadora de discos los bordes de cada pasada reciben distinta dosis: una franja de una sola pasada es poco confiable (guía OFN p.26)."})
    if metodo is None:
        q.append("¿El fertilizante va en la línea con la sembradora o al voleo? Cambia el ancho de franja y la confiabilidad del ensayo.")
    if not trial.get("testigo_sin_p"):
        q.append("¿Querés sumar un testigo sin fósforo? Sin él no se sabe si el lote responde a P: si ninguno de los dos productos supera al testigo, la comparación entre productos dice poco.")
    q.append("¿Fertilizaste con fósforo este lote en las últimas campañas? Un residual alto reduce la chance de ver diferencias.")
    if "P_Bray_ppm" in soil:
        p_blocks = []
        for b in res["blocks"]:
            m = ~geometry_mask([mapping(unary_union(b["strips"]))], soil["P_Bray_ppm"].shape, prof_r["transform"])
            p_blocks.append(round(float(np.nanmean(soil["P_Bray_ppm"][m])), 1))
        if min(p_blocks) > CFG["p_bray_no_response_ppm"]:
            lim.append({"nivel": "advierte", "codigo": "p-bray-alto", "mensaje": f"Todos los bloques tienen P Bray alto ({p_blocks} ppm): es poco probable ver diferencias entre fuentes de fósforo."})
        else:
            lim.append({"nivel": "info", "codigo": "p-bray-por-bloque", "mensaje": f"P Bray medio por bloque: {p_blocks} ppm (respuesta probable por debajo de {CFG['p_bray_response_ppm']} ppm)."})
    else:
        lim.append({"nivel": "advierte", "codigo": "sin-p-bray", "mensaje": "Sin P Bray georreferenciado no se pueden priorizar las zonas donde el fósforo limita el rinde. Cargá el análisis con la plantilla."})
    return lim, q


def n_per_treatment(trial):
    out, notes = {}, []
    for t, items in trial["detalle_tratamientos"].items():
        total = 0.0
        for it in items:
            kg = it["dosis"]
            if it["unidad"].lower().startswith("l"):
                dens = it.get("densidad_kg_l")
                if dens is None:
                    dens = 1.0
                    notes.append(f"No se informó la densidad de {it['producto']}: se asumió 1 kg/L para calcular su N.")
                kg *= dens
            total += kg * it.get("N_pct", 0) / 100
        out[t] = round(total, 1)
    return out, sorted(set(notes))


def nitrogen_checks(trial, res):
    lim, q = [], []
    n, notes = n_per_treatment(trial)
    lim.append({"nivel": "info", "codigo": "n-por-tratamiento", "mensaje": "N aportado por tratamiento (kg N/ha): " + ", ".join(f"{t}: {v}" for t, v in n.items())})
    lim += [{"nivel": "info", "codigo": "nota-nitrogeno", "mensaje": x} for x in notes]
    det = trial["detalle_tratamientos"]

    def urea(t):
        return sum(it["dosis"] for it in det[t] if it["producto"].lower().startswith("urea"))

    def others(t):
        return [it for it in det[t] if not it["producto"].lower().startswith("urea")]

    ref = trial.get("testigo") or max(n, key=n.get)
    for t in det:
        extra = others(t)
        if not extra:
            continue
        names = ", ".join(it["producto"] for it in extra)
        control = [u for u in det if u != t and not others(u) and abs(urea(u) - urea(t)) < 1e-6]
        if not control:
            lim.append({"nivel": "advierte", "codigo": "falta-testigo-urea-reducida", "mensaje": f"'{t}' combina {urea(t):.0f} kg/ha de urea con {names}, pero no hay un tratamiento con {urea(t):.0f} kg/ha de urea sola. Sin él no se puede saber si el efecto es del producto o de que el lote no necesitaba más N."})
        else:
            lim.append({"nivel": "info", "codigo": "contrastes-nitrogeno", "mensaje": f"'{t}' contra '{control[0]}' aísla el efecto de {names}; '{t}' contra '{ref}' responde si {names} puede reemplazar urea."})
        removed = (urea(ref) - urea(t)) * 0.46
        product_n = sum(it["dosis"] * (it.get("densidad_kg_l") or 1.0 if it["unidad"].lower().startswith("l") else 1)
                        * it.get("N_pct", 0) / 100 for it in extra)
        if removed > 0 and product_n < CFG["product_n_negligible"] * removed:
            lim.append({"nivel": "info", "codigo": "producto-casi-sin-n", "mensaje": f"{names} aporta {product_n:.2f} kg N/ha y se quitan {removed:.0f} kg N/ha de urea. El ensayo no compara fuentes de N a igual dosis: evalúa si el producto hace que el cultivo aproveche mejor el N del suelo. Tiene sentido si el lote tiene N disponible; en un lote pobre en N el riesgo de perder rinde es alto."})
    if res["margin"] == 0:
        lim.append({"nivel": "advierte", "codigo": "sin-borde-n", "mensaje": "Sin margen entre franjas: en ensayos de N las plantas del borde toman N de la franja vecina (guía OFN p.14). Conviene descartar los surcos de borde en la cosecha."})
    else:
        lim.append({"nivel": "info", "codigo": "margen-como-borde", "mensaje": f"Los {res['margin']:.1f} m que no se cosechan a cada lado de la franja funcionan como borde: evitan que el N de una franja beneficie a la vecina."})
    if any(b["frac_bajo"] > 0 for b in res["blocks"]):
        lim.append({"nivel": "info", "codigo": "bloques-en-bajo-n", "mensaje": "Algunos bloques tocan bajos: si se anegan, el N se pierde por desnitrificación y puede confundir el resultado."})
    q.append("¿Tenés nitratos de presiembra (0-60 cm)? Con N disponible alto es más probable que la urea reducida no pierda rinde, y eso cambia cómo leer el resultado.")
    q.append("¿Cuál fue el cultivo antecesor? Después de soja hay más N disponible que después de maíz o trigo.")
    q.append("¿En qué estado aplicás la urea y con qué fertilizadora? ¿Al voleo o incorporada?")
    q.append("El producto foliar se aplica en V6. ¿Tenés pulverizadora propia o contratada? Va a hacer falta registrar fecha, hora, viento y temperatura de la aplicación.")
    q.append("¿Qué precio de urea y de Nutreo N usamos para el resultado económico?")
    if len(det) <= 3:
        q.append("¿Querés sumar un cuarto tratamiento con la dosis habitual de urea más Nutreo N? Respondería si el producto suma rinde además de la urea, aunque baja las repeticiones que entran.")
    return lim, q, n


def run_design(kmz, d, trial, soil_dir=None):
    """Diseña el ensayo sin escribir archivos. Devuelve (propuesta, franjas, ctx); ctx es None si el
    ancho es imposible, y si no trae las capas que usa la figura de main(). soil_dir: carpeta con el
    suelo_capas.tif del ensayo (por defecto, la del lote)."""
    L, prof_r = load_layers(d / "capas_zonificacion.tif")
    px_ha = abs(prof_r["transform"].a * prof_r["transform"].e) / 1e4
    depth, low = ponding_layer(d, prof_r, L["dentro"] == 1)
    L["bajo"] = low.astype("float32")
    sw = strip_width(trial_machines(trial), trial["ancho_cabezal_m"], CFG["min_harvest_margin_m"])
    if sw is None:
        msg = {"nivel": "bloquea", "codigo": "ancho-imposible", "mensaje": f"No hay un ancho de franja menor a {CFG['max_strip_m']} m que puedan aplicar todas las máquinas del tratamiento y cosechar el cabezal.",
               "opciones": ["Usar corte por secciones en la pulverizadora", "Aplicar todos los tratamientos con la misma máquina", "Cambiar de fertilizadora"]}
        return {"ensayo": trial["nombre"], "limitaciones": [msg]}, {"type": "FeatureCollection", "features": []}, None
    to_utm = Transformer.from_crs("EPSG:4326", prof_r["crs"], always_xy=True).transform
    to_wgs = Transformer.from_crs(prof_r["crs"], "EPSG:4326", always_xy=True).transform
    field_u = transform(to_utm, read_kmz_polygon(kmz))
    excl_u = unary_union(raster_polys(L["exclusion"] == 1, prof_r)).buffer(CFG["exclusion_buffer_m"])
    core_u = field_u.buffer(-CFG["headland_m"]).difference(excl_u)
    soil = {}
    soil_tif = Path(soil_dir or d) / "suelo_capas.tif"
    if soil_tif.exists():
        with rasterio.open(soil_tif) as s:
            soil = {k: s.read(i + 1) for i, k in enumerate(s.descriptions)}
    prio = pixel_priority(L, PROFILES[trial["objetivo"]], soil)

    rect = field_u.minimum_rotated_rectangle
    xs, ys = rect.exterior.coords.xy
    edges = [(xs[i + 1] - xs[i], ys[i + 1] - ys[i]) for i in range(2)]
    long_edge = max(edges, key=lambda e: math.hypot(*e))
    theta_long = math.degrees(math.atan2(long_edge[1], long_edge[0])) % 180
    thetas = [trial["orientacion_grados"]] if trial.get("orientacion_grados") is not None else [theta_long, (theta_long + 90) % 180]

    results = [design(field_u, core_u, t, trial, sw, L, prof_r, prio) for t in thetas]
    for r in results:
        r["global"] = float(np.mean([b["score"] for b in r["blocks"]])) if r["blocks"] else 0.0
        r["net_mean"] = float(np.mean([b["net_m"] for b in r["blocks"]])) if r["blocks"] else 0.0
    # Scores within ~5 points are a tie: prefer longer strips (more yield points, fewer turns)
    best = max(results, key=lambda r: (len(r["blocks"]) >= CFG["min_blocks"], round(r["global"] / 5), r["net_mean"]))

    rng = np.random.default_rng(trial["semilla"])
    trts = trial["tratamientos"]
    orders = balanced_orders(len(trts), len(best["blocks"]), rng)
    feats = []
    for i, b in enumerate(best["blocks"], 1):
        b["asignacion"] = [trts[k] for k in orders[i - 1]]
        for j, st in enumerate(b["strips"]):
            feats.append({"type": "Feature", "geometry": mapping(transform(to_wgs, st)),
                          "properties": {"bloque": i, "franja": j + 1, "tratamiento": b["asignacion"][j]}})
    franjas = {"type": "FeatureCollection", "features": feats}

    field_ha = field_u.area / 1e4
    excl_ha = float(((L["exclusion"] == 1) & (L["dentro"] == 1)).sum() * px_ha)
    summary_path = d / "zonificacion_resumen.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    lim, q = limitations_and_questions(trial, best, L, px_ha, field_ha, excl_ha, summary)
    ydir = d / "rindes_z"
    yield_camps = sorted(f.stem.split("_")[-1] for f in ydir.glob("rinde_z_*.tif")) if ydir.exists() else []
    fuentes = {"productividad": f"mapas de rinde en {yield_camps} + NDVI en el resto" if yield_camps else "solo NDVI satelital",
               "suelo": sorted(soil) if soil else "sin análisis cargado"}
    if not yield_camps:
        lim.append({"nivel": "info", "codigo": "sin-mapas-rinde", "mensaje": "No hay mapas de rinde cargados: la productividad histórica sale solo del NDVI satelital, que satura en años buenos."})
    if not soil:
        lim.append({"nivel": "advierte", "codigo": "sin-analisis-suelo", "mensaje": "Sin análisis de suelo georreferenciado. Podés cargarlo con la plantilla de Excel."})
    if trial["objetivo"] == "fertilizacion_p":
        lp, qp = fertilization_checks(trial, best, soil, prof_r)
        lim += lp
        q += qp
    n_aporte = None
    if trial["objetivo"] == "fertilizacion_n":
        ln, qn, n_aporte = nitrogen_checks(trial, best)
        lim += ln
        q += qn
    low_ha = float(low.sum() * px_ha)
    if low_ha > 0:
        q.append(f"El relieve marca {low_ha:.1f} ha de bajos sin salida. ¿Se anegan después de lluvias fuertes?")
    proposal = {
        "ensayo": trial["nombre"], "objetivo": trial["objetivo"], "semilla_aleatorizacion": trial["semilla"],
        "ancho_franja_m": best["width"], "pasadas_cosecha_por_franja": best["passes"],
        "como_aplica_cada_maquina": best["como_aplica"], "aporte_N_kg_ha": n_aporte, "bajos_ha": round(low_ha, 1),
        "orientacion_grados": round(best["theta"], 1), "score_global": round(best["global"]),
        "alternativas": [{"orientacion_grados": round(r["theta"], 1), "bloques_posibles": len(r["candidates"]),
                          "bloques_elegidos": len(r["blocks"]), "score_global": round(r["global"]),
                          "largo_neto_medio_m": round(r["net_mean"])} for r in results],
        "zonas": zone_table(L, prio, px_ha),
        "bloques": [{"bloque": i, "tratamientos_en_orden": b["asignacion"], "largo_neto_m": round(b["net_m"]),
                     "score": round(b["score"]), "zona_dominante": ZONE_NAMES.get(b["zona"], "-"),
                     "sesgo_historico_z": round(b["bias_hist"], 2), "sesgo_anios_secos_z": round(b["bias_secos"], 2),
                     "desbalance_manejo": round(b["desbalance_manejo"], 2), "fraccion_en_bajo": round(b["frac_bajo"], 3)}
                    for i, b in enumerate(best["blocks"], 1)],
        "area_ensayo_ha": round(sum(st.area for b in best["blocks"] for st in b["strips"]) / 1e4, 1),
        "fuentes_de_datos": fuentes,
        "balance_posiciones": {t: [sum(1 for b in best["blocks"] if b["asignacion"][pos] == t) for pos in range(len(trts))]
                               for t in trts},
        "limitaciones": lim, "preguntas_para_el_productor": q,
    }
    ctx = {"L": L, "prof_r": prof_r, "prio": prio, "field_u": field_u, "excl_u": excl_u, "best": best}
    return proposal, franjas, ctx


def main():
    kmz, d, trial_path = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    trial = json.loads(trial_path.read_text(encoding="utf-8"))
    name = trial_path.parent.name if trial_path.stem == "escenario" else trial_path.stem
    out = d / f"diseno_{name}"
    out.mkdir(exist_ok=True)
    proposal, franjas, ctx = run_design(kmz, d, trial)
    (out / "propuesta.json").write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    if ctx is None:
        print(proposal["limitaciones"][0])
        return
    (out / "franjas.geojson").write_text(json.dumps(franjas), encoding="utf-8")
    L, prof_r, prio, field_u, excl_u, best = (ctx[k] for k in ("L", "prof_r", "prio", "field_u", "excl_u", "best"))
    trts, lim = trial["tratamientos"], proposal["limitaciones"]

    fig, ax = plt.subplots(1, 2, figsize=(13, 8))
    from rasterio.plot import plotting_extent
    ext = plotting_extent(L["z_medio"], prof_r["transform"])
    ax[0].imshow(np.where(L["exclusion"] == 1, np.nan, prio * 100), extent=ext, cmap="RdYlGn", vmin=0, vmax=100)
    ax[0].set_title("Score de prioridad por píxel (0-100)")
    ax[1].imshow(L["z_secos"], extent=ext, cmap="RdYlGn", vmin=-2, vmax=2, alpha=0.6)
    ax[1].set_title(f"{trial['nombre']}: franjas sobre NDVI de años secos")
    colors = plt.cm.tab10.colors
    from matplotlib.colors import ListedColormap
    for a in ax:
        a.imshow(np.where(L["bajo"] > 0, 1.0, np.nan), extent=ext, cmap=ListedColormap(["#2b8cbe"]), alpha=0.5)
        a.plot(*field_u.exterior.xy, "k-", lw=1)
        for g in getattr(excl_u, "geoms", [excl_u]):
            a.fill(*g.exterior.xy, color="grey", alpha=0.6)
        a.set_axis_off()
    for i, b in enumerate(best["blocks"], 1):
        for j, st in enumerate(b["strips"]):
            k = trts.index(b["asignacion"][j])
            ax[1].fill(*st.exterior.xy, color=colors[k], alpha=0.85, ec="k", lw=0.3)
        c = unary_union(b["strips"]).centroid
        ax[1].text(c.x, c.y, f"B{i}\n{b['score']:.0f}", ha="center", va="center", fontsize=8, weight="bold")
    ax[1].legend(handles=[plt.Rectangle((0, 0), 1, 1, color=colors[k]) for k in range(len(trts))], labels=trts, loc="lower right")
    fig.tight_layout()
    fig.savefig(out / "diseno.png", dpi=100)

    print(json.dumps({k: proposal[k] for k in ["ensayo", "ancho_franja_m", "pasadas_cosecha_por_franja", "orientacion_grados",
                                                "score_global", "alternativas", "area_ensayo_ha"]}, ensure_ascii=False))
    for b in proposal["bloques"]:
        print(" ", b)
    print("Zonas:")
    for z in proposal["zonas"]:
        print(" ", z)
    print("Limitaciones:")
    for l in lim:
        print(f"  [{l['nivel']}] {l['mensaje']}")


if __name__ == "__main__":
    main()
