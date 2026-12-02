"""Bütün qrafiklər üçün vahid üslub və qrafik funksiyaları (matplotlib)."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .config import CHARTS_DIR  # noqa: E402

NAVY = "#14233B"
AMBER = "#B7791F"
TEAL = "#2F7F73"
RED = "#B23A3A"
GREY = "#A0AAB4"
LIGHT = "#D3DAE1"
AZ_MONTHS = ["Yan", "Fev", "Mar", "Apr", "May", "İyn", "İyl", "Avq", "Sen", "Okt", "Noy", "Dek"]

plt.rcParams.update({
    "figure.dpi": 150, "savefig.dpi": 150, "font.size": 10,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": NAVY,
    "axes.edgecolor": LIGHT, "axes.labelcolor": "#3A4656", "xtick.color": "#3A4656",
    "ytick.color": "#3A4656", "axes.grid": True, "grid.color": "#E4E8EC", "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
})


def _save(fig, name: str) -> str:
    path = CHARTS_DIR / name
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def monthly_turnover(df: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(9, 4.2))
    labels = [AZ_MONTHS[m - 1] for m in pd.to_datetime(df["month"]).dt.month]
    ax.bar(labels, df["turnover_azn"] / 1000, color=NAVY, width=0.65)
    ax.set_ylabel("Xərc dövriyyəsi, min AZN")
    ax.set_title("Aylıq xərc dövriyyəsi (AZN) və uğurlu əməliyyatların payı, 2025")
    ax2 = ax.twinx()
    ax2.plot(labels, df["success_rate_pct"], color=AMBER, marker="o", linewidth=2)
    ax2.set_ylabel("Uğurlu əməliyyatlar, %", color=AMBER)
    ax2.set_ylim(80, 100)
    ax2.grid(False)
    ax2.spines["right"].set_visible(True)
    return _save(fig, "01_monthly_turnover.png")


def amount_distribution(amounts: np.ndarray, mean: float, median: float) -> str:
    fig, ax = plt.subplots(figsize=(9, 4.2))
    bins = np.logspace(np.log10(max(amounts.min(), 0.5)), np.log10(amounts.max()), 50)
    ax.hist(amounts, bins=bins, color=TEAL, alpha=0.85)
    ax.set_xscale("log")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.axvline(median, color=AMBER, linewidth=2, label=f"Median = {median:.2f} AZN")
    ax.axvline(mean, color=RED, linewidth=2, linestyle="--", label=f"Orta = {mean:.2f} AZN")
    ax.set_xlabel("Əməliyyat məbləği, AZN (loqarifmik şkala)")
    ax.set_ylabel("Əməliyyat sayı")
    ax.set_title("Uğurlu əməliyyatların məbləğ paylanması")
    ax.legend(frameon=False)
    return _save(fig, "02_amount_distribution.png")


def failure_by_type(df: pd.DataFrame) -> str:
    names = {"deposit": "Mədaxil", "payment": "Ödəniş", "withdrawal": "Məxaric",
             "transfer_out": "Köçürmə (çıxan)", "transfer_in": "Köçürmə (daxil olan)"}
    d = df.set_index("txn_type").reindex(list(names)).dropna(subset=["total"])
    fig, ax = plt.subplots(figsize=(9, 4.2))
    labels = [names[i] for i in d.index]
    ok = d["total"] - d["failed"] - d["pending"]
    ax.barh(labels, ok, color=NAVY, label="Uğurlu")
    ax.barh(labels, d["insufficient_funds"], left=ok, color=AMBER, label="Balans çatmadı")
    ax.barh(labels, d["technical_error"], left=ok + d["insufficient_funds"], color=RED, label="Texniki xəta")
    ax.barh(labels, d["pending"], left=ok + d["failed"], color=GREY, label="Gözləmədə")
    for i, (t, p) in enumerate(zip(d["total"], d["failed_pct"])):
        ax.text(t * 1.01, i, f"{p:.1f}% uğursuz", va="center", fontsize=9, color="#3A4656")
    ax.set_xlabel("Əməliyyat sayı")
    ax.set_xlim(0, d["total"].max() * 1.22)
    ax.set_title("Əməliyyat növləri və uğursuzluq səbəbləri")
    ax.invert_yaxis()
    ax.legend(frameon=False, loc="lower right", fontsize=8)
    return _save(fig, "03_failure_by_type.png")


def city_balances(df: pd.DataFrame) -> str:
    d = df.sort_values("avg_balance")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.barh(d["city"], d["avg_balance"], color=TEAL, label="Orta")
    ax.scatter(d["median_balance"], d["city"], color=AMBER, zorder=3, label="Median")
    ax.set_xlabel("Balans, AZN")
    ax.set_title("Şəhərlər üzrə istifadəçi balansı (AZN pul kisələri)")
    ax.legend(frameon=False, loc="lower right")
    return _save(fig, "04_city_balances.png")


def merchant_categories(df: pd.DataFrame) -> str:
    d = df.sort_values("total_azn")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.barh(d["merchant_category"], d["total_azn"] / 1000, color=NAVY)
    for y, (v, n) in enumerate(zip(d["total_azn"] / 1000, d["payments"])):
        ax.text(v * 1.01, y, f"{v:,.1f}k · {n} ödəniş", va="center", fontsize=8.5, color="#3A4656")
    ax.set_xlim(0, (d["total_azn"] / 1000).max() * 1.28)
    ax.set_xlabel("Ödənişlərin cəmi, min AZN")
    ax.set_title("Ödəniş kateqoriyaları üzrə xərclər")
    return _save(fig, "05_merchant_categories.png")


def insert_benchmark(df: pd.DataFrame) -> str:
    n = df["rows"].max()
    d = df[df["rows"] == n].sort_values("rows_per_sec")
    colors = [RED if m == "row_commit" else (TEAL if m == "copy" else NAVY) for m in d["method"]]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.barh(d["label"], d["rows_per_sec"], color=colors)
    ax.set_xscale("log")
    for y, (v, s) in enumerate(zip(d["rows_per_sec"], d["seconds_median"])):
        ax.text(v * 1.08, y, f"{v:,.0f} sətir/san  ({s:.2f} san)", va="center", fontsize=9)
    ax.set_xlim(d["rows_per_sec"].min() / 2, d["rows_per_sec"].max() * 12)
    ax.set_xlabel("Sürət, sətir/saniyə (loqarifmik şkala)")
    ax.set_title(f"{n:,} sətrin PostgreSQL-ə yazılması: beş üsulun müqayisəsi")
    return _save(fig, "06_insert_benchmark.png")


def insert_scaling(df: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(9, 4.2))
    palette = {"row_commit": RED, "row_single_tx": GREY, "executemany": NAVY,
               "to_sql_multi": AMBER, "copy": TEAL}
    for method, g in df.groupby("method", sort=False):
        ax.plot(g["rows"], g["seconds_median"], marker="o", linewidth=2,
                color=palette[method], label=g["label"].iloc[0])
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Sətir sayı")
    ax.set_ylabel("Vaxt, saniyə (log)")
    ax.set_title("Sətir sayı artdıqca yazma vaxtı")
    ax.legend(frameon=False, fontsize=8)
    return _save(fig, "07_insert_scaling.png")


def concurrency(res: dict) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(9, 4.2), sharey=True)
    for ax, mode, title in [(axes[0], "naive", "Kilidsiz (naive)"),
                            (axes[1], "locked", "SELECT ... FOR UPDATE")]:
        r = res[mode]
        vals = [r["expected_from"], r["actual_from"], r["expected_to"], r["actual_to"]]
        cols = [LIGHT, RED if r["actual_from"] != r["expected_from"] else TEAL,
                LIGHT, RED if r["actual_to"] != r["expected_to"] else TEAL]
        x = ["Göndərən\ngözlənilən", "Göndərən\nfaktiki", "Alan\ngözlənilən", "Alan\nfaktiki"]
        ax.bar(x, vals, color=cols)
        for i, v in enumerate(vals):
            ax.text(i, v + 15, f"{v:,.0f}", ha="center", fontsize=9)
        ax.set_title(title)
        ax.tick_params(axis="x", labelsize=8)
    axes[0].set_ylabel("Balans, AZN")
    fig.suptitle(f"{res['naive']['threads']} paralel köçürmə × 10 AZN", color=NAVY, fontweight="bold")
    return _save(fig, "08_concurrency.png")
