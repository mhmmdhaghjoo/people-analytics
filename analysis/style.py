"""One chart style for every figure in the project (same colours as the Power BI theme)."""
import matplotlib.pyplot as plt
import seaborn as sns

NAVY, BLUE, AMBER, TEAL, RED, GREY = "#14213D", "#1F4E79", "#E9A23B", "#2A9D8F", "#D1495B", "#8D99AE"
PALETTE = [BLUE, AMBER, TEAL, RED, GREY, NAVY]


def apply() -> None:
    sns.set_theme(style="whitegrid", palette=PALETTE, font_scale=1.0)
    plt.rcParams.update({
        "figure.dpi": 110,
        "savefig.dpi": 150,
        "savefig.bbox": "tight",
        "axes.titleweight": "bold",
        "axes.titlesize": 13,
        "axes.titlelocation": "left",
        "axes.titlepad": 22,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#C9CED6",
        "grid.color": "#E6E9EE",
    })


def subtitle(ax, text: str) -> None:
    """Grey one-line takeaway under the chart title."""
    ax.text(0, 1.01, text, transform=ax.transAxes, fontsize=9.5, color="#5C6673", va="bottom")
