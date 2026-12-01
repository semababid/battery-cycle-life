import json
from pathlib import Path

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
import streamlit as st

ROOT = Path(__file__).parent
DATA = ROOT / "app_data"  # small bundle made by scripts/make_app_data.py
MODELS = ROOT / "models"

ALL = ["log_var", "q2", "q_max_minus_q2", "ir_change", "charge_time_first5", "t_avg_mean"]
SETS = {
    "Primary test": "test_primary",
    "Later batch": "test_secondary",
    "Training cells": "train",
}

st.set_page_config(page_title="Battery cycle life", layout="wide")


@st.cache_data
def load_data():
    # one table holds both the cell info (batch, policy) and the model inputs
    cells = pd.read_csv(DATA / "cells.csv", index_col="cell_id")
    cycles = pd.read_parquet(DATA / "capacity.parquet")
    curves = pd.read_parquet(DATA / "delta_q.parquet")
    voltage = np.load(DATA / "voltage.npy")
    return cells, cycles, curves, voltage


@st.cache_resource
def load_models():
    # the two models from notebooks 09 and 11, saved by scripts/save_models.py
    info = json.loads((MODELS / "info.json").read_text())
    line = joblib.load(MODELS / "line.joblib")
    net = joblib.load(MODELS / "elastic_net.joblib")
    return line, net, info["scikit-learn"]


def cell_order(cell_id):
    batch, number = cell_id[1:].split("c")
    return int(batch), int(number)


cells, cycles, curves, voltage = load_data()
line, net, saved_with = load_models()
train_ids = cells.index[cells["split"] == "train"]

st.title("How long will this battery cell last?")
st.write(
    "The models see only the first 100 charge cycles of a cell and predict how many cycles it will last "
    "before its capacity drops to 80%. Pick a cell to see its data, what two models predict, and how long it really lasted. "
    "The data is the 124 cells from Severson et al. (2019)."
)
st.caption("On a phone, the cell picker is in the menu behind the » at the top left.")

# shown on every run, not only the first one, if the installed version differs
if saved_with != sklearn.__version__:
    st.warning(f"The models were saved with scikit-learn {saved_with}, this is {sklearn.__version__}.")

with st.sidebar:
    set_name = st.radio("Cells", list(SETS))
    ids = sorted(cells.index[cells["split"] == SETS[set_name]], key=cell_order)
    cell = st.selectbox("Cell", ids)
    st.caption(f"Charging policy: {cells.loc[cell, 'policy']}")
    st.caption(f"Batch {cells.loc[cell, 'batch']}")

row = cells.loc[[cell]]
actual = row["cycle_life"].item()
pred_line = 10 ** line.predict(row[["log_var"]])[0]
pred_net = 10 ** net.predict(row[ALL])[0]

col1, col2, col3 = st.columns(3)
col1.metric("Actual life", f"{actual:,.0f} cycles")
col2.metric("Line on ΔQ variance", f"{pred_line:,.0f} cycles", f"{pred_line - actual:+,.0f} off", delta_color="off")
col3.metric("Elastic Net, 6 features", f"{pred_net:,.0f} cycles", f"{pred_net - actual:+,.0f} off", delta_color="off")

if set_name == "Training cells":
    st.caption("Both models were fitted on these cells, so predictions here are not a fair test.")
elif set_name == "Later batch":
    st.caption(
        "This batch was cycled about a year later with a changed setup. "
        "Here the one-feature line did better overall than the Elastic Net (notebook 11)."
    )

left, right = st.columns(2)

with left:
    d = cycles[(cycles["cell_id"] == cell) & (cycles["cycle"] > 1)]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.axvspan(0, 100, color="tab:green", alpha=0.12, label="what the models see")
    ax.plot(d["cycle"], d["q_discharge"], color="tab:blue")
    ax.axhline(0.88, color="grey", linestyle="--", linewidth=1, label="end of life (0.88 Ah)")
    ax.axvline(actual, color="black", linewidth=1, label="actual life")
    ax.axvline(pred_line, color="tab:orange", linewidth=2, linestyle="--", label="predicted: line")
    ax.axvline(pred_net, color="tab:purple", linewidth=2, linestyle="-.", label="predicted: Elastic Net")
    ax.set_ylim(0.86, 1.1)
    ax.set_xlim(0, max(actual, pred_line, pred_net) * 1.05)
    ax.set_xlabel("cycle")
    ax.set_ylabel("discharge capacity (Ah)")
    ax.set_title("Capacity over the whole life")
    ax.legend(fontsize=8, loc="lower left")
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

with right:
    fig, ax = plt.subplots(figsize=(6, 4))
    for other in train_ids:
        ax.plot(curves.loc[other].values, voltage, color="lightgrey", linewidth=0.7)
    ax.plot(curves.loc[cell].values, voltage, color="tab:blue", linewidth=2)
    ax.axvline(0, color="grey", linewidth=0.5)
    ax.set_xlabel("ΔQ = Q100 - Q10 (Ah)")
    ax.set_ylabel("voltage (V)")
    ax.set_title("ΔQ(V) of this cell (grey: training cells)")
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)
    st.caption("A deeper, wider dip usually means a shorter life.")

with st.expander("The six features of this cell"):
    table = pd.DataFrame({
        "this cell": row[ALL].iloc[0],
        "training median": cells.loc[train_ids, ALL].median(),
    })
    st.dataframe(table.style.format("{:.4f}"))
