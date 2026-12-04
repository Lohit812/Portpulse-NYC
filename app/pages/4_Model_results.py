import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from common import page, processed, report_table, show

cfg = page("Machine-learning results")
metrics = report_table(cfg, "model_metrics_test")
exp = st.sidebar.radio("Experiment", list(metrics["experiment"].unique()))
if exp == "destination_known_oracle":
    st.warning("This experiment gives the model the terminal of the vessel's *eventual* berth. That fails the "
               "feature-availability audit; it is shown only as an upper bound for a setting where a pre-arrival "
               "schedule supplies the destination.")
st.caption("All figures on this page use the held-out test period (the last part of the timeline), scored once. "
           "No training-set performance is shown.")
splits = report_table(cfg, "model_split_summary")
st.dataframe(splits, hide_index=True, use_container_width=True)

m = metrics[metrics["experiment"] == exp]
st.subheader("Models A–E on identical test visits (hours)")
st.dataframe(m[["model", "n", "mae", "median_ae", "rmse", "p90_ae"]].round(3), hide_index=True, use_container_width=True)
boot = report_table(cfg, "model_mae_bootstrap")
b = boot[(boot["experiment"] == exp) & (boot["cluster"] == "calendar_week") & ~boot["quantity"].str.contains(" - ")]
fig = go.Figure(go.Bar(y=m["model"], x=m["mae"], orientation="h",
                       error_x=dict(type="data", symmetric=False, array=b["ci_high"].to_numpy() - m["mae"].to_numpy(),
                                    arrayminus=m["mae"].to_numpy() - b["ci_low"].to_numpy())))
fig.update_xaxes(title="test MAE (hours), 95% week-block bootstrap interval")
fig.update_yaxes(autorange="reversed")
show(cfg, fig, f"Baseline comparison — {exp}")
diffs = boot[(boot["experiment"] == exp) & boot["quantity"].str.contains("E_lightgbm") & boot["quantity"].str.contains(" - ")]
st.caption("MAE differences involving LightGBM (an interval containing 0 means no demonstrated difference):")
st.dataframe(diffs[["cluster", "quantity", "estimate", "ci_low", "ci_high", "n_clusters"]].round(3), hide_index=True,
             use_container_width=True)

preds = processed(cfg, "test_predictions.parquet")
p = preds[(preds["experiment"] == exp) & (preds["model"] == "E_lightgbm")]
c1, c2 = st.columns(2)
with c1:
    fig = go.Figure(go.Scatter(
        x=p["pre_terminal_elapsed_hours"], y=p["prediction_hours"], mode="markers",
        error_y=dict(type="data", symmetric=False, array=p["interval_high_log"] - p["prediction_hours"],
                     arrayminus=p["prediction_hours"] - p["interval_low_log"], thickness=0.6, width=0)))
    top = float(max(p["pre_terminal_elapsed_hours"].max(), p["prediction_hours"].max()))
    fig.add_trace(go.Scatter(x=[0, top], y=[0, top], mode="lines", line=dict(dash="dash", color="grey"), showlegend=False))
    fig.update_xaxes(title="observed (hours)")
    fig.update_yaxes(title="predicted with 90% conformal interval (hours)")
    show(cfg, fig, "LightGBM: predicted vs observed, test period")
with c2:
    resid = (p["prediction_hours"] - p["pre_terminal_elapsed_hours"]).rename("prediction - observed (hours)")
    show(cfg, px.histogram(resid, nbins=40), "LightGBM residuals, test period")

st.subheader("Prediction-interval coverage")
cov = report_table(cfg, "interval_coverage")
st.dataframe(cov[cov["experiment"] == exp].drop(columns="experiment").round(3), hide_index=True, use_container_width=True)
st.caption("Split-conformal intervals calibrated on an earlier period. Arrivals are time-dependent and the "
           "distribution shifts, so the usual finite-sample coverage guarantee does not apply; read the empirical "
           "coverage, not the nominal one.")

st.subheader("SHAP (TreeSHAP from LightGBM, log1p-hours scale)")
shap = report_table(cfg, "model_shap_global")
s = shap[shap["experiment"] == exp].head(15)
fig = px.bar(s, x="mean_abs_shap_log1p_hours", y="feature", orientation="h")
fig.update_yaxes(autorange="reversed")
show(cfg, fig, "Global importance on the test period — association, not causation")
local = report_table(cfg, "model_shap_local")
st.dataframe(local[local["experiment"] == exp].drop(columns="experiment").round(3), hide_index=True, use_container_width=True)
stab = report_table(cfg, "model_shap_stability")
st.caption(f"Rank correlation of feature importance between the early and late halves of the development period: "
           f"{stab.loc[stab['experiment'] == exp, 'spearman_rank_correlation'].iloc[0]:.2f}")
