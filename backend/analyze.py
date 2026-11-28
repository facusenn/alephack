"""Análisis DBCA sobre promedios por franja (la franja es la unidad experimental, guía OFN p.39)."""
import itertools

import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats


def strip_means(points):
    return (points.groupby(["strip_id", "block", "treatment"], as_index=False)["yield_kg_ha"]
            .agg(rinde="mean", n="size"))


def contrasts(means, control):
    """OLS rinde ~ tratamiento + bloque; contraste de cada tratamiento contra el testigo
    con IC 95% t sobre los gl residuales y P(supera al testigo)."""
    fit = smf.ols(f"rinde ~ C(treatment, Treatment('{control}')) + C(block)", data=means).fit()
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
                    "p_beats_control": 1 - stats.t.cdf(-est / se, df)}
    return out


def single_strip_pairs(means, control, treatment):
    """Todas las comparaciones 'una franja contra otra' que haría un productor sin bloques."""
    a = means[means.treatment == treatment].rinde
    b = means[means.treatment == control].rinde
    return pd.Series([x - y for x, y in itertools.product(a, b)])
