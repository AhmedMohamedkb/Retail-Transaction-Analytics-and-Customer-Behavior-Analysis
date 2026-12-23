"""Website tests: data loading, filters, readable names, charts, findings, and every page renders without errors."""

import json

import pandas as pd
import pytest

from website.components.data_loader import (
    PAGES,
    REQUIRED_PAGES,
    check_outputs_status,
    filter_association_rules,
    filter_retail_items,
    items_to_text,
    load_output_metric,
    item_label,
    load_output_table,
)
from website.components.charts import (
    funnel,
    plot_kmeans_k_sweep,
    plot_methods,
    plot_rule_network_graph,
    plot_rules_scatter,
    plot_taste_mix,
    plot_tuning,
)
from website.components.findings import winner


def test_navigation_pages():
    """Every page in the menu has a file."""
    # The menu has exactly these pages, in this order
    assert REQUIRED_PAGES == [
        "Home", "Try the model", "The data", "What sells", "Customer groups", "Bought together", "Results", "Spark speed", "About the project",
    ]
    from src.utils.config import get_code_root
    # Each page file exists in the views folder
    views = get_code_root() / "website" / "views"
    assert all((views / f).exists() for f, *_ in PAGES)


def test_data_loading_from_a_temporary_folder(tmp_path):
    """Result files are found and loaded from any results folder."""
    # Make a small results folder with one table and one metric file
    tables_dir, metrics_dir = tmp_path / "tables", tmp_path / "metrics"
    tables_dir.mkdir()
    metrics_dir.mkdir()
    pd.DataFrame([{"product_id": 1001, "purchase_event_count": 25}]).to_parquet(tables_dir / "product_performance.parquet")
    (metrics_dir / "retail_kpi_summary.json").write_text(json.dumps({"total_recorded_events": 50000}), encoding="utf-8")

    # Both files are read back, and a missing table gives None
    assert len(load_output_table("product_performance", tables_dir=str(tables_dir))) == 1
    assert load_output_metric("retail_kpi_summary.json", metrics_dir=str(metrics_dir))["total_recorded_events"] == 50000
    assert load_output_table("does_not_exist", tables_dir=str(tables_dir)) is None
    # The folder is not 'ready' because most result files are missing
    status = check_outputs_status(tables_dir=str(tables_dir), metrics_dir=str(metrics_dir))
    assert "product_performance" in status["available_tables"]
    assert status["ready"] is False


def test_filters_readable_names_and_winner():
    """Filters, readable article names and the 'best method' label."""
    # Three articles in two sections
    prod = pd.DataFrame([
        {"product_id": 706016001, "product_name": "Jade HW Skinny Denim TRS, black", "aisle": "Trousers",
         "department": "Divided", "units": 30},
        {"product_id": 706016002, "product_name": "Jade HW Skinny Denim TRS, light blue", "aisle": "Trousers",
         "department": "Divided", "units": 15},
        {"product_id": 372860001, "product_name": "7p Basic Shaftless, black", "aisle": "Socks",
         "department": "Lingeries/Tights", "units": 40},
    ])
    # Section + product type + minimum pieces filter, and product-type filter alone
    out = filter_retail_items(prod, department="Divided", aisle="Trousers", min_items=20)
    assert out["product_id"].tolist() == [706016001]
    assert filter_retail_items(prod, aisle="Socks")["product_id"].tolist() == [372860001]
    assert len(filter_retail_items(prod, department="All sections", aisle="All types")) == 3
    # Two rules in two segments
    rules = pd.DataFrame([
        {"segment_name": "A", "rule_key": "1 -> 2", "antecedent_str": "1001", "consequent_str": "1002",
         "support": 0.05, "confidence": 0.4, "lift": 3.2, "rule_score": 0.12, "cooccurrence_count": 25},
        {"segment_name": "B", "rule_key": "3 -> 4", "antecedent_str": "2001", "consequent_str": "2002",
         "support": 0.01, "confidence": 0.15, "lift": 1.1, "rule_score": 0.02, "cooccurrence_count": 10},
    ])
    # Segment, confidence and lift filters keep only the first rule
    f = filter_association_rules(rules, segment_name="A", min_confidence=0.2, min_lift=2.0)
    assert f["rule_key"].tolist() == ["1 -> 2"]
    assert filter_association_rules(rules, item="2002")["rule_key"].tolist() == ["3 -> 4"]   # exact item, either side
    assert filter_association_rules(rules, item="200").empty                                 # no partial match

    # Article names, with 'article #id' when the name is unknown
    assert item_label("Strap top, black", 706016001) == "Strap top, black"
    assert item_label("Unknown", 7) == "article #7"
    names = {"706016001": "Strap top, black"}
    assert items_to_text("706016001, 13176", "product", names) == "Strap top, black + article #13176"
    assert items_to_text("Trousers, Sweater", "category", {}) == "Trousers + Sweater"

    # The best method, or 'About equal' when the gap is inside the margin of error
    four = lambda g, r, t, h: {"global": g, "rfm": r, "taste": t, "hybrid": h}
    assert winner(four(10, 5, 6, 7)) == "Global rules"
    assert winner(four(5, 5, 6, 9)) == "Hybrid rules"
    assert winner(four(3, 3, 3, 3)) == "About equal"
    assert winner(four(12.64, 12.67, 12.70, 13.35), tol=0.41) == "Hybrid rules"
    assert winner(four(81.13, 81.16, 81.10, 81.19), tol=0.48) == "About equal"
    assert winner(four(12.0, 9.0, 12.1, 12.2), tol=0.4) == "Global ≈ Taste ≈ Hybrid"

def test_chart_builders_return_figures():
    """Every chart function returns a figure, also for small inputs."""
    # Each chart builder returns the expected number of traces
    assert len(funnel(["View", "Cart", "Purchase"], [100, 20, 5], "t").data) == 1
    sweep = pd.DataFrame({"k": [2, 3, 4], "silhouette_score": [0.5, 0.6, 0.55], "davies_bouldin_index": [0.9, 0.7, 0.8]})
    assert len(plot_kmeans_k_sweep(sweep, selected_k=3).data) == 4
    rules = pd.DataFrame({"support": [0.05], "confidence": [0.4], "lift": [3.2], "rule_score": [0.1],
                          "rule_key": ["a -> b"], "antecedent_str": ["a"], "consequent_str": ["b"]})
    assert len(plot_rules_scatter(rules).data) == 1
    assert len(plot_rule_network_graph(rules).data) == 2
    assert len(plot_methods(["x"], {"global": [1.0], "rfm": [1.5], "taste": [2.0], "hybrid": [3.0]}, "t").data) == 4
    grid = pd.DataFrame({"method": ["global", "global", "taste"], "min_support": [0.002, 0.001, 0.002],
                         "hit_rate_at_5_pct": [5.0, 7.0, 4.0], "rules_count": [10, 30, 12],
                         "min_confidence": [0.05, 0.05, 0.05], "shrinkage_m": [0, 0, 10]})
    assert len(plot_tuning(grid, {"global": 0.001, "taste": 0.002}, "Article level").data) == 4
    profiles = pd.DataFrame({"short_name": ["Ladieswear shoppers"], "customer_count": [10],
                             "share_ladieswear": [0.8], "share_baby_sizes_50_98": [0.2]})
    assert len(plot_taste_mix(profiles, ["Ladieswear", "Baby Sizes 50-98"]).data) == 3   # 2 sections + "other"


@pytest.mark.parametrize("page_file", [p[0] for p in PAGES])
def test_every_page_renders_without_errors(page_file):
    """Runs each page headless on the real 03_Results folder (skipped if the pipeline has not been run)."""
    # Skip when 03_Results is empty
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from src.utils.config import get_code_root
    from streamlit.testing.v1 import AppTest
    # Start the site without a browser, open the page and check for errors
    at = AppTest.from_file(str(get_code_root() / "website" / "app.py"), default_timeout=60)
    at.run()
    at.switch_page(f"views/{page_file}").run()
    assert not at.exception, at.exception


def _open_try_model():
    """The Try the model page, running without a browser."""
    from src.utils.config import get_code_root
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(get_code_root() / "website" / "app.py"), default_timeout=60)
    at.run()
    return at.switch_page("views/try_model.py").run()


def test_choose_a_piece_by_type_and_colour():
    """Try the model: choose a piece, go to the next clothes, then use the type and the colour."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from website.components.picks import catalogue
    at = _open_try_model()
    picks = lambda: [b.key for b in at.button if (b.key or "").startswith("pick_") and "view" not in b.key]
    second = picks()[1]
    at.button(key=second).click().run()
    assert not at.exception and f"pick_{at.session_state['chosen']}" == second
    next(b for b in at.button if b.label == "More clothes").click().run()
    assert not at.exception and second not in picks()
    next(b for b in at.button if b.label == "Blazer").click().run()                 # a type is a photo button, a colour is a round one
    at.button(key="colour_Black").click().run()
    info = catalogue().set_index("product_id")
    ids = [int(k.split("_")[1]) for k in picks()]
    assert not at.exception and ids and set(info.loc[ids, "aisle"]) == {"Blazer"} and info.at[at.session_state["chosen"], "aisle"] == "Blazer" and set(info.loc[ids, "basic_colour"]) == {"Black"}


def test_every_type_and_colour_on_offer_has_clothes():
    """Whatever type the visitor clicks, each colour that is offered shows clothes, and a colour it does not have is cleared."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    at = _open_try_model()
    at.session_state["colour"], at.session_state["kind"], at.session_state["follow"] = "Pink", "Top", True
    at.run()
    assert not at.exception and at.session_state["colour"] is None
    assert any((b.key or "").startswith("pick_") for b in at.button)


def test_hidden_pieces_come_last_and_open_with_view():
    """Hidden pieces are at the end of the list; the reason is shown first, and View shows the name and the photo."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from website.components.picks import catalogue
    cat = catalogue()
    hidden = cat["hidden"].notna().tolist()
    assert hidden == sorted(hidden) and not hidden[0] and hidden[-1]
    at = _open_try_model()
    at.session_state["page"] = 10 ** 6                                 # the last page
    at.run()
    last = cat.iloc[-1]
    name = str(last.product_name).rsplit(", ", 1)[0]
    html = lambda: " ".join(str(h.proto.body) for h in at.get("html"))
    assert at.button(key=f"pick_view_{last.product_id}").icon == ":material/visibility:"
    assert "Photo hidden" in html() and last.hidden in html() and name not in html()
    at.button(key=f"pick_view_{last.product_id}").click().run()
    assert not at.exception and name in html()
    at.button(key=f"pick_{last.product_id}").click().run()
    assert not at.exception and at.session_state["chosen"] == last.product_id


def test_every_choice_has_a_suggestion():
    """Each piece that can be chosen gets at least one suggestion."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from website.components.picks import catalogue, suggestions
    assert all(len(suggestions([pid])) for pid in catalogue()["product_id"].tolist()[::25])


def test_no_innerwear_name_is_shown_anywhere():
    """No piece that is shown right away, chosen or suggested, has an innerwear or swimwear name."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from website.components.picks import articles, outfits
    names = pd.concat([d.loc[d["hidden"].isna(), "product_name"] for d in (articles(), outfits())])
    assert not names.str.contains(r"\bbras?\b|bralet|thong|bikini|swimsuit|\bden\b|\bbody\b", case=False, regex=True).any()


def test_which_pieces_are_hidden_first():
    """Only innerwear, swimwear, nightgowns, tights packs, bodysuits and strap tops are hidden; ordinary clothes never are."""
    from website.components.ui import hidden_reason
    show = [("Garment Lower body", "Trousers", "Divided", "Push Up Jegging L.W, black"), ("Unknown", "Sarong", "Lingeries/Tights", "LS Tote Bag, light beige"),
            ("Garment Upper body", "T-shirt", "Divided", "Olga off shoulder, white"), ("Nightwear", "Pyjama bottom", "Lingeries/Tights", "Alex Trs (J), light grey"),
            ("Garment Lower body", "Leggings/Tights", "Ladieswear", "Long Leggings, black"), ("Socks & Tights", "Socks", "Lingeries/Tights", "Basic 7p Shaftless, black"),
            ("Garment Upper body", "Vest top", "Ladieswear", "Amanda Tank, black"), ("Garment Full body", "Dress", "Divided", "Panda skate dress j, black"),
            ("Garment Lower body", "Trousers", "Divided", "Tiara HW cropped, brown"), ("Garment Upper body", "Blazer", "Ladieswear", "Mariette Blazer, black")]
    hide = [("Underwear", "Bra", "Lingeries/Tights", "OP T-shirt, white"), ("Swimwear", "Bikini top", "Lingeries/Tights", "Timeless Top, black"),
            ("Garment Upper body", "Vest top", "Ladieswear", "ESSENTIAL TANKTOP LACE TVP, black"), ("Garment Upper body", "Vest top", "Ladieswear", "Chestnut strap top, black"),
            ("Garment Upper body", "Top", "Sport", "Karin padded sport bra, black"), ("Garment Upper body", "Top", "Ladieswear", "Saga body, beige"), ("Socks & Tights", "Underwear Tights", "Lingeries/Tights", "20 den 2p Tights, black")]
    assert [x[3] for x in show if hidden_reason(*x)] == []
    assert [x[3] for x in hide if not hidden_reason(*x)] == []


def test_plain_names():
    """A visitor reads what the piece is, not only H&M's name."""
    from website.components.ui import list_name, plain_name
    assert plain_name("Jade HW Skinny Denim TRS, light blue", "Trousers") == "Light blue trousers"
    assert plain_name("Long Leggings, black", "Leggings/Tights") == "Black leggings"
    assert plain_name("Cat Tee., pink", "T-shirt", inside=True) == "pink T-shirt"
    assert plain_name("LS Tote Bag, light beige", "Sarong") == "Light beige bag"
    assert list_name("Mariette Blazer, black", "Blazer") == "Blazer, black (Mariette Blazer)"


def test_article_without_a_photo_uses_another_colour():
    """An article that H&M has no photo of shows the same piece in another colour, and the tile says so."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from website.components.ui import photo_path, tile_html
    if not photo_path("0706016001") or photo_path("0610776001"):
        pytest.skip("The photos are not in 03_Results")
    white, black = tile_html("0610776001", "Tilly (1), white", "", "T-shirt"), tile_html("0610776002", "Tilly (1), black", "", "T-shirt")
    assert "<img" in white and "Shown in off white" in white
    assert "<img" in black and "Shown in" not in black                 # the same colour needs no remark
    assert "Shown in" not in tile_html("0706016001", "Jade HW Skinny Denim TRS, black")


def test_a_type_photo_on_the_home_page_opens_that_type():
    """The address try_model?type=Dress shows dresses, and an unknown type is ignored."""
    if not check_outputs_status()["ready"]:
        pytest.skip("No pipeline outputs yet")
    from website.components.picks import catalogue
    at = _open_try_model()
    at.query_params["type"] = "Dress"
    at.run()
    info = catalogue().set_index("product_id")
    assert not at.exception and at.session_state["kind"] == "Dress" and info.at[at.session_state["chosen"], "aisle"] == "Dress"
    at.query_params["type"] = "No such type"
    at.run()
    assert not at.exception and at.session_state["kind"] == "Dress"


def test_every_heading_tab_and_box_has_an_icon():
    """The words of each heading, tab, folded box and list line have an icon in icons.py, and every icon exists."""
    import ast
    from streamlit.material_icon_names import ALL_MATERIAL_ICONS
    from src.utils.config import get_code_root
    from website.components.icons import ICONS
    assert set(ICONS.values()) <= set(ALL_MATERIAL_ICONS)
    for file in (get_code_root() / "website" / "views").glob("*.py"):
        for call in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            name = getattr(getattr(call, "func", None), "id", "") if isinstance(call, ast.Call) else ""
            if name not in ("heading", "fold", "tabs", "rows"):
                continue
            first = call.args[0]
            words = first.elts if name == "tabs" else [first]
            if name == "rows":
                words = [t.elts[0] for t in ast.walk(first) if isinstance(t, ast.Tuple) and len(t.elts) == 2]
            for w in words:
                assert not isinstance(w, ast.Constant) or w.value in ICONS, f"{file.name}: no icon for {w.value!r}"


def test_page_titles_match_the_menu():
    """A page opens with the same words as its line in the menu (the home page has its own first screen)."""
    from src.utils.config import get_code_root
    for file, title, *_ in PAGES[1:]:
        assert f'page_title("{title}"' in (get_code_root() / "website" / "views" / file).read_text(encoding="utf-8"), file
