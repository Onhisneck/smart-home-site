from pathlib import Path

import matplotlib as mpl
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
CHARTS = HERE / "charts"
INTEREST = ["Да", "Скорее да", "Скорее нет", "Нет"]
BLUE, TEAL, ORANGE = "#24569a", "#18786e", "#a94e16"

mpl.rcParams.update({
    "font.size": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "svg.fonttype": "none",
    "svg.hashsalt": "smart-home-analysis",
})


def number(value):
    return f"{value:g}".replace(".", ",")


def percent(value):
    return f"{value:.1f}".replace(".", ",") + "%"


def read_table(filename):
    table = pd.read_csv(DATA / filename, encoding="utf-8-sig")
    if table.empty or table.isna().any().any():
        raise ValueError(f"В таблице {filename} отсутствуют данные")
    return table


def chart(title, subtitle, height=3.8):
    fig = Figure(figsize=(9, height), layout="constrained")
    fig.suptitle(title, fontweight="bold", fontsize=17)
    ax = fig.subplots()
    ax.set_title(subtitle, fontsize=11, color="#475b73", pad=12)
    return fig, ax


def save(fig, name):
    fig.savefig(CHARTS / f"{name}.svg", metadata={"Date": None})


def market_value(market, indicator, year, unit):
    selected = market.loc[
        (market["indicator"] == indicator) & (market["year"] == year) & (market["unit"] == unit),
        "value",
    ]
    return [float(part) for part in selected.item().split("–")]


def market_charts(market):
    russia = "Доля домохозяйств РФ с технологиями «умного дома»"
    world = "Доля домохозяйств в мире с технологиями «умного дома»"
    estimates = [
        ("Россия, 2019 · факт", russia, 2019, BLUE),
        ("Россия, 2024 · оценка", russia, 2024, BLUE),
        ("Мир, 2024 · оценка", world, 2024, TEAL),
        ("Россия, 2025 · прогноз", russia, 2025, ORANGE),
    ]
    fig, ax = chart("Распространённость умного дома", "Доля домохозяйств по данным публикаций")
    for pos, (label, indicator, year, color) in enumerate(estimates):
        values = market_value(market, indicator, year, "%")
        ax.plot(values, [pos] * len(values), color=color, marker="o", linewidth=3)
        ax.annotate("–".join(map(number, values)) + "%", (values[-1], pos),
                    xytext=(8, 0), textcoords="offset points", va="center")
    ax.set_yticks(range(len(estimates)), [row[0] for row in estimates])
    ax.set_ylim(len(estimates) - 0.5, -0.5)
    ax.set_xlim(0, ax.get_xlim()[1] * 1.18)
    ax.set_xlabel("Доля домохозяйств, %")
    ax.grid(axis="x", alpha=0.25)
    save(fig, "01_adoption")

    sales = "Объём продаж устройств «умного дома» в России"
    values = [market_value(market, sales, year, "млрд долл.")[0] for year in (2022, 2025)]
    fig, ax = chart("Продажи устройств умного дома в России", "Оценка и прогноз НТЦ ГРЦ")
    bars = ax.bar(["2022 · оценка", "2025 · прогноз"], values, width=0.48, color=[BLUE, ORANGE])
    bars[1].set_hatch("//")
    bars[1].set_edgecolor("#783608")
    ax.bar_label(bars, labels=[number(value) for value in values], padding=4)
    ax.set_ylabel("Млрд долл. США")
    ax.set_ylim(0, max(values) * 1.18)
    ax.grid(axis="y", alpha=0.25)
    save(fig, "02_sales")


def interest_chart(survey):
    counts = pd.crosstab(survey["interested_in_installation"], survey["ready_to_leave_online_request"])
    counts = counts.reindex(index=INTEREST, columns=["Да", "Нет"], fill_value=0)
    totals = counts.sum(axis=1)
    shares = counts.div(totals.where(totals > 0), axis="index") * 100
    fig, ax = chart("Интерес к установке и готовность оставить заявку",
                    f"Учебный опрос · {len(survey)} анкет · проценты внутри каждой строки")
    ax.imshow(shares, cmap="Blues", vmin=0, vmax=100, aspect="auto", interpolation="nearest")
    ax.set_yticks(range(len(counts)), [f"{label} (n = {n})" for label, n in totals.items()])
    ax.set_xticks([0, 1], ["Готовы оставить заявку", "Не готовы"])
    ax.set_ylabel("Интерес к установке")
    for i, j in np.ndindex(counts.shape):
        share = shares.iat[i, j]
        label = f"{counts.iat[i, j]} · {percent(share)}" if pd.notna(share) else "Нет анкет"
        ax.text(j, i, label, ha="center", va="center", color="white" if share > 60 else "#162842")
    save(fig, "03_interest_request")


def preference_chart(answers, title, group, name):
    counts = answers.value_counts()
    fig, ax = chart(title, f"Учебный опрос · {group} · n = {len(answers)}")
    if not counts.empty:
        shares = counts / len(answers) * 100
        bars = ax.barh(counts.index, shares, color=TEAL)
        bars[0].set_color(BLUE)
        labels = [f"{n} · {percent(p)}" for n, p in zip(counts, shares)]
        ax.bar_label(bars, labels=labels, padding=4)
        ax.set_xlim(0, shares.max() * 1.3)
        ax.invert_yaxis()
    else:
        ax.text(0.5, 0.5, "В этой группе нет анкет", transform=ax.transAxes, ha="center")
    ax.set_xlabel("Доля анкет в группе, %")
    ax.grid(axis="x", alpha=0.25)
    save(fig, name)


def housing_chart(survey):
    groups = survey.groupby("housing_type")
    sizes = groups.size().sort_values(ascending=False)
    shares = groups[["interested", "ready"]].mean().loc[sizes.index] * 100
    y = np.arange(len(sizes))
    fig, ax = chart("Интерес и готовность к заявке по типу жилья",
                    "Учебный опрос · доли внутри каждого типа жилья", 4.1)
    for column, offset, color, label in [
        ("interested", -0.18, BLUE, "Интерес к установке"),
        ("ready", 0.18, TEAL, "Готовность к заявке"),
    ]:
        bars = ax.barh(y + offset, shares[column], height=0.32, color=color, label=label)
        ax.bar_label(bars, labels=[percent(p) for p in shares[column]], padding=4)
    ax.set_yticks(y, [f"{name} (n = {n})" for name, n in sizes.items()])
    ax.invert_yaxis()
    ax.set_xlim(0, 110)
    ax.set_xlabel("Доля анкет, %")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2, frameon=False)
    ax.grid(axis="x", alpha=0.25)
    save(fig, "06_housing")


def budget_chart(interested):
    budgets = interested.loc[interested["budget_rub"] > 0]
    stats = []
    for housing, group in budgets.groupby("housing_type", sort=False):
        values = group["budget_rub"].to_numpy() / 1000
        q1, q3 = np.percentile(values, [25, 75])
        median = np.median(values)
        span = 1.5 * (q3 - q1)
        within = (values >= q1 - span) & (values <= q3 + span)
        stats.append({
            "label": f"{housing}\n(n = {len(values)})", "med": median, "q1": q1, "q3": q3,
            "whislo": min(q1, values[within].min()), "whishi": max(q3, values[within].max()),
            "fliers": values[~within],
        })
    fig, ax = chart("Бюджет на установку по типу жилья",
                    "Заинтересованные с положительным бюджетом · линия внутри коробки показывает медиану", 4.4)
    if stats:
        ax.bxp(stats, showfliers=True, patch_artist=True, widths=0.45,
               boxprops={"facecolor": "#c9e6e1"}, medianprops={"color": BLUE, "linewidth": 2})
        for pos, item in enumerate(stats, start=1):
            ax.annotate(number(item["med"]), (pos + 0.24, item["med"]),
                        xytext=(3, 0), textcoords="offset points", va="center", color=BLUE)
    else:
        ax.text(0.5, 0.5, "В этой группе нет анкет", transform=ax.transAxes, ha="center")
    ax.set_ylabel("Бюджет, тыс. руб.")
    ax.grid(axis="y", alpha=0.25)
    save(fig, "07_budget")


def main():
    market = read_table("smart_home_market_russia.csv")
    survey = read_table("potential_clients_survey_synthetic.csv")
    if survey["respondent_id"].duplicated().any():
        raise ValueError("В опросе есть повторяющиеся идентификаторы")
    if not (survey["interested_in_installation"].isin(INTEREST).all()
            and survey["ready_to_leave_online_request"].isin(["Да", "Нет"]).all()):
        raise ValueError("Неизвестный вариант ответа об интересе или заявке")

    survey["interested"] = survey["interested_in_installation"].isin(["Да", "Скорее да"])
    survey["ready"] = survey["ready_to_leave_online_request"].eq("Да")
    interested = survey.loc[survey["interested"]]
    leads = interested.loc[interested["ready"]]

    CHARTS.mkdir(exist_ok=True)
    market_charts(market)
    interest_chart(survey)
    preference_chart(interested["priority_function"], "Приоритетные функции умного дома",
                     "заинтересованы в установке", "04_functions")
    preference_chart(leads["preferred_contact"], "Предпочтительный способ связи",
                     "заинтересованы и готовы оставить заявку", "05_contact")
    housing_chart(survey)
    budget_chart(interested)
    print(f"Построено 7 графиков. Рыночных показателей: {len(market)}. Анкет: {len(survey)}.")


if __name__ == "__main__":
    main()
