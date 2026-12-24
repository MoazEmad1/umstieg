from pathlib import Path

import polars as pl

here = Path(__file__).parent
width, height = 880, 402
left, top, side, gap = 60, 122, 224, 50
font = "system-ui, -apple-system, 'Segoe UI', sans-serif"
themes = {
    "light": {
        "surface": "#ffffff",
        "ink": "#191919",
        "soft": "#666666",
        "grid": "#e7e7e7",
        "axis": "#c2c2c2",
        "model": "#257de0",
        "feed": "#f47230",
    },
    "dark": {
        "surface": "#0d1117",
        "ink": "#efefef",
        "soft": "#9c9c9c",
        "grid": "#262b33",
        "axis": "#474747",
        "model": "#338ced",
        "feed": "#e76624",
    },
}


def points() -> pl.DataFrame:
    return (
        pl.read_csv(here / "days.csv", infer_schema_length=None)
        .filter(
            pl.col("table") == "brier",
            pl.col("subset") == "all",
            pl.col("walk") == "listed",
            pl.col("model").is_in(["model", "feed"]),
        )
        .group_by("model", "minutes", "tenth")
        .agg(pl.col("rows", "sum_p", "held").sum())
        .with_columns(
            predicted=pl.col("sum_p") / pl.col("rows"), share=pl.col("held") / pl.col("rows")
        )
        .sort("model", "minutes", "tenth")
    )


def text(x: float, y: float, words: str, fill: str, size: int = 13, **more: str) -> str:
    extra = "".join(f' {name.replace("_", "-")}="{value}"' for name, value in more.items())
    return f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}"{extra}>{words}</text>'


def dot(x: float, y: float, fill: str, ring: str) -> str:
    return (
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="{fill}" stroke="{ring}" '
        'stroke-width="2"/>'
    )


def line(x1: float, y1: float, x2: float, y2: float, stroke: str, more: str = "") -> str:
    return f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{stroke}"{more}/>'


def panel(rows: pl.DataFrame, minutes: int, start: float, colors: dict[str, str]) -> list[str]:
    bottom = top + side
    halo = {
        "font_weight": "600",
        "stroke": colors["surface"],
        "stroke_width": "4",
        "paint_order": "stroke",
    }
    dashes = ' stroke-width="1.5" stroke-dasharray="6 4"'
    out = [
        text(
            start,
            top - 14,
            f"{minutes} minutes before arrival",
            colors["ink"],
            14,
            font_weight="600",
        )
    ]
    for tick in (0, 25, 50, 75, 100):
        x, y = start + side * tick / 100, bottom - side * tick / 100
        out.append(line(start, y, start + side, y, colors["axis" if tick == 0 else "grid"]))
        out.append(text(x, bottom + 19, f"{tick}%", colors["soft"], 12, text_anchor="middle"))
        if start == left:
            out.append(text(start - 10, y + 4, f"{tick}%", colors["soft"], 12, text_anchor="end"))
    out.append(line(start, bottom, start + side, top, colors["soft"], dashes))
    for row in rows.filter(pl.col("minutes") == minutes).sort("model", descending=True).to_dicts():
        x, y = start + side * row["predicted"], bottom - side * row["share"]
        out.append(dot(x, y, colors[row["model"]], colors["surface"]))
        if row["model"] == "feed":
            out.append(text(x + 9, y - 3, f"{row['share']:.0%}", colors["ink"], **halo))
    return out


def picture(rows: pl.DataFrame, colors: dict[str, str]) -> str:
    million = rows.filter(pl.col("model") == "model", pl.col("minutes") == 5)["rows"].sum() / 1e6
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="{font}" role="img">',
        "<title>How often connections held, against what was predicted</title>",
        f'<rect width="{width}" height="{height}" fill="{colors["surface"]}"/>',
        text(
            16,
            28,
            "How often connections held, against what was predicted",
            colors["ink"],
            18,
            font_weight="600",
        ),
        text(
            16,
            49,
            f"{million:.0f} million possible transfers, 8 to 21 December 2026",
            colors["soft"],
        ),
        dot(22, 73, colors["model"], colors["surface"]),
        text(34, 77.5, "Model, in steps of 10 points", colors["ink"]),
        dot(236, 73, colors["feed"], colors["surface"]),
        text(248, 77.5, "Feed: no (0%) or yes (100%)", colors["ink"]),
        line(446, 73, 474, 73, colors["soft"], ' stroke-width="1.5" stroke-dasharray="6 4"'),
        text(482, 77.5, "As many held as predicted", colors["ink"]),
    ]
    for place, minutes in enumerate((5, 10, 20)):
        out += panel(rows, minutes, left + place * (side + gap), colors)
    middle = left + (3 * side + 2 * gap) / 2
    out.append(
        text(middle, height - 14, "Predicted probability", colors["soft"], text_anchor="middle")
    )
    out.append(
        text(
            0,
            0,
            "Connections that held",
            colors["soft"],
            text_anchor="middle",
            transform=f"translate(16 {top + side / 2:g}) rotate(-90)",
        )
    )
    return "\n".join([*out, "</svg>", ""])


rows = points()
for name, colors in themes.items():
    (here / f"picture-{name}.svg").write_text(picture(rows, colors))
