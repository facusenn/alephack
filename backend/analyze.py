"""Análisis DBCA sobre promedios por franja (la franja es la unidad experimental, guía OFN p.39).

`report()` arma la respuesta de POST /analyze (contrato en docs/SPEC.md).
"""
import itertools

import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats
from statsmodels.stats.anova import anova_lm

from backend import config as cfg

STATES = {  # estado -> (color, texto); tabla 2A del design review
    "conviene": ("verde", None),
    "no_paga": ("ámbar", "Rinde más, pero no paga el insumo"),
    "poca_seguridad": ("ámbar", "Puede ser, con poca seguridad"),
    "sin_evidencia": ("rojo", "No hay evidencia de que rinda más"),
    "sin_diferencia": ("gris", "No hay diferencia demostrable (puede ser por pocas repeticiones)"),
    "bloqueado": ("gris_oscuro", None),
}


STATE_RANK = ["conviene", "poca_seguridad", "no_paga", "sin_diferencia", "sin_evidencia"]


def strip_means(points):
    return (points.groupby(["strip_id", "block", "treatment"], as_index=False)["yield_kg_ha"]
            .agg(rinde="mean", n="size"))


def _fit(means, control):
    return smf.ols(f"rinde ~ C(treatment, Treatment('{control}')) + C(block)", data=means).fit()


def contrasts(means, control):
    """OLS rinde ~ tratamiento + bloque; contraste de cada tratamiento contra el testigo
    con IC 95% t sobre los gl residuales, P(supera al testigo) y p-valor bilateral."""
    fit = _fit(means, control)
    df = fit.df_resid
    tcrit = stats.t.ppf(0.975, df)
    out = {}
    for name, est in fit.params.items():
        if not name.startswith("C(treatment"):
            continue
        trt = name.split("[T.")[1].rstrip("]")
        se = fit.bse[name]
        out[trt] = {"estimate": est, "se": se, "ci_low": est - tcrit * se,
                    "ci_high": est + tcrit * se, "df": df,
                    "p_beats_control": 1 - stats.t.cdf(-est / se, df),
                    "p_value": 2 * (1 - stats.t.cdf(abs(est / se), df))}
    return out


def f_test(means, control):
    """Prueba F de tratamientos en el DBCA (guía OFN p.42: contrastes de a pares solo si es significativa)."""
    table = anova_lm(_fit(means, control), typ=2)
    p = float(table.loc[table.index.str.startswith("C(treatment"), "PR(>F)"].iloc[0])
    return {"p_valor": p, "significativa": p < cfg.F_ALPHA}, table


def evidence(p_value):
    """Texto OFN por p-valor; si no es significativo, aclara que puede ser por pocas repeticiones."""
    text = next(t for limit, t in cfg.OFN_EVIDENCE if p_value < limit)
    if p_value >= cfg.OFN_NO_EVIDENCE_P:
        text += " (puede ser que no haya efecto, o mucha variabilidad o pocas repeticiones)"
    return text


def economics(c, price_usd_t, extra_cost_usd_ha):
    """Margen, break-even y P(superar el break-even) de un contraste."""
    be = extra_cost_usd_ha / price_usd_t * 1000
    return {"break_even_kg_ha": be,
            "p_beats_break_even": 1 - stats.t.cdf((be - c["estimate"]) / c["se"], c["df"]),
            "margin_usd_ha": c["estimate"] / 1000 * price_usd_t - extra_cost_usd_ha}


def traffic_light(c, mode, has_warnings, f_significant):
    """Estado del semáforo para un contraste. Modo B (default) por P(supera al testigo) y margen;
    modo A por P(superar break-even), con la regla F."""
    if mode == "A":
        if not f_significant:
            return "sin_diferencia"
        p = c["p_beats_break_even"]
        if p >= cfg.P_GREEN and not has_warnings:
            return "conviene"
        if p >= cfg.P_RED:
            return "poca_seguridad"
        return "no_paga" if c["p_beats_control"] >= cfg.P_RED else "sin_evidencia"
    p = c["p_beats_control"]
    if p < cfg.P_RED:
        return "sin_evidencia"
    if c["margin_usd_ha"] <= 0:
        return "no_paga"
    if p < cfg.P_GREEN or has_warnings:
        return "poca_seguridad"
    return "conviene"


def _source_name(term):
    return "tratamiento" if term.startswith("C(treatment") else "bloque" if term.startswith("C(block") else "residual"


def _kg(v):
    return f"{v:+,.0f}".replace(",", ".")


def single_strip_pairs(means, control, treatment):
    """Todas las comparaciones 'una franja contra otra' que haría un productor sin bloques."""
    a = means[means.treatment == treatment].rinde
    b = means[means.treatment == control].rinde
    return pd.Series([x - y for x, y in itertools.product(a, b)])


def report(kept, counts, design, control, treatments, price_usd_t, extra_costs_usd_ha,
           rule="iqr", mode="B", true_effects=None):
    """Informe en el formato del contrato. kept/counts salen de clean(); extra_costs por tratamiento."""
    means = strip_means(kept)
    strip_label = {s["strip_id"]: (s["block"], s.get("franja", s["strip_id"] + 1)) for s in design["strips"]}
    warnings = []
    for s in design["strips"]:
        n = int(means.loc[means.strip_id == s["strip_id"], "n"].sum())
        b, f = strip_label[s["strip_id"]]
        if n == 0:
            warnings.append({"codigo": "franja-vacia", "franja": f, "bloque": b,
                             "mensaje": f"La franja {f} del bloque {b} quedó sin puntos y no entra en el análisis."})
        elif n < cfg.MIN_CLEAN_POINTS:
            warnings.append({"codigo": "franja-pocos-puntos", "franja": f, "bloque": b,
                             "mensaje": f"La franja {f} del bloque {b} quedó con {n} puntos limpios "
                                        f"(se recomiendan {cfg.MIN_CLEAN_POINTS})."})
    removed = {k: v for k, v in counts.items() if k not in ("total", "limpios")}
    limpieza = {"regla": rule, "total": counts["total"], "limpios": counts["limpios"], "motivos": removed}
    franjas_out = [{"strip_id": s["strip_id"], "bloque": strip_label[s["strip_id"]][0],
                    "franja": strip_label[s["strip_id"]][1], "tratamiento": s["treatment"],
                    "rinde_kg_ha": round(float(means.loc[means.strip_id == s["strip_id"], "rinde"].mean()))
                    if (means.strip_id == s["strip_id"]).any() else None,
                    "puntos_limpios": int(means.loc[means.strip_id == s["strip_id"], "n"].sum()),
                    "problema": next((w["codigo"] for w in warnings
                                      if (w["bloque"], w["franja"]) == strip_label[s["strip_id"]]), None)}
                   for s in design["strips"]]
    base = {"limpieza": limpieza, "advertencias": warnings, "franjas": franjas_out}

    blocks_per_trt = means.groupby("treatment")["block"].nunique().reindex(treatments, fill_value=0)
    short = blocks_per_trt[blocks_per_trt < cfg.MIN_BLOCKS_TO_ANALYZE]
    if len(short):
        t, n = short.index[0], int(short.iloc[0])
        return {**base, "titular": {"estado": "bloqueado", "color": STATES["bloqueado"][0],
                                     "tratamiento": t, "texto": f"No se puede analizar: {t} quedó con {n} bloques"},
                "contrastes": [], "prueba_f": None, "franja_unica": None, "detalle_tecnico": None}

    cs = contrasts(means, control)
    ftest, table = f_test(means, control)
    rows = []
    for t in [t for t in treatments if t != control]:
        c = {**cs[t], **economics(cs[t], price_usd_t, extra_costs_usd_ha.get(t, 0))}
        c["state"] = traffic_light(c, mode, bool(warnings), ftest["significativa"])
        rows.append((t, c))
    # titular = mejor decisión: primero el mejor estado del semáforo, después el mayor margen
    best_t, best = max(rows, key=lambda r: (-STATE_RANK.index(r[1]["state"]), r[1]["margin_usd_ha"]))
    color, text = STATES[best["state"]]
    if best["state"] == "conviene":
        text = (f"Conviene: {_kg(best['estimate'])} kg/ha y "
                f"{'+' if best['margin_usd_ha'] >= 0 else '-'}US$ {abs(best['margin_usd_ha']):.0f}/ha")
    pairs = single_strip_pairs(means, control, best_t)
    return {
        **base,
        "titular": {"estado": best["state"], "color": color, "tratamiento": best_t, "texto": text},
        "contrastes": [{"tratamiento": t, "estimado_kg_ha": round(c["estimate"]),
                        "ic95_kg_ha": [round(c["ci_low"]), round(c["ci_high"])],
                        "p_supera_testigo": round(float(c["p_beats_control"]), 3),
                        "break_even_kg_ha": round(c["break_even_kg_ha"]),
                        "p_supera_break_even": round(float(c["p_beats_break_even"]), 3),
                        "margen_usd_ha": round(c["margin_usd_ha"]), "evidencia": evidence(c["p_value"]),
                        "estado": c["state"]} for t, c in rows],
        "prueba_f": {"p_valor": round(ftest["p_valor"], 4), "significativa": ftest["significativa"]},
        "franja_unica": {"tratamiento": best_t, "n_comparaciones": len(pairs),
                         "min_kg_ha": round(pairs.min()), "max_kg_ha": round(pairs.max()),
                         **({"efecto_real_kg_ha": true_effects[best_t]} if true_effects else {})},
        "detalle_tecnico": {
            "gl_residuales": int(best["df"]),
            "se_kg_ha": {t: round(c["se"]) for t, c in rows},
            "p_valor_bilateral": {t: round(float(c["p_value"]), 4) for t, c in rows},
            "anova": [{"fuente": _source_name(i), "gl": float(r["df"]), "suma_cuadrados": round(float(r["sum_sq"])),
                       "F": None if pd.isna(r["F"]) else round(float(r["F"]), 2),
                       "p": None if pd.isna(r["PR(>F)"]) else round(float(r["PR(>F)"]), 4)}
                      for i, r in table.iterrows()],
        },
    }
