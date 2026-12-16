from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from PIL import Image
from typer.testing import CliRunner

from deedum import ConfigError, DeedumError
from deedum.cli import app
from deedum.layout import (
    MARKER,
    LayoutFinding,
    LayoutReport,
    check_layout,
    chromium,
    clip,
    page_rel,
    prepare_shots,
    shoot_image,
    shot_path,
    shrink,
    zoom,
)

ROOT = "/"
HOME = ROOT  # the home page, as a page argument
DEMO = "/demo/"
STYLE = "<style>body{margin:0;font:16px/1.4 sans-serif}</style>"


def page(body: str, head: str = STYLE) -> str:
    return f"<!doctype html><html><head>{head}</head><body>{body}</body></html>"


def put(folder: Path, rel: str, text: str) -> None:
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _launches() -> bool:
    try:
        with chromium():
            return True
    except DeedumError:
        return False


# CI installs Chromium; a missing browser there must fail, not skip.
needs_browser = pytest.mark.skipif(
    not os.environ.get("CI") and not _launches(),
    reason="Playwright Chromium is not installed (uv run playwright install chromium)",
)


@pytest.fixture
def site(tmp_path: Path) -> Path:
    folder = tmp_path / "site"
    folder.mkdir()
    return folder


def run(site: Path, tmp_path: Path, **kwargs) -> LayoutReport:
    return check_layout(site, ROOT, shots=tmp_path / "shots", **kwargs)


def kinds(report: LayoutReport) -> list[tuple[str, str, int]]:
    return [(f.page, f.kind, f.width) for f in report.findings]


@needs_browser
def test_a_clean_page_has_no_findings_and_a_screenshot(
    site: Path, tmp_path: Path
) -> None:
    put(site, "index.html", page("<h1>Hello</h1><p>Short text.</p>"))
    report = run(site, tmp_path)
    assert report.findings == []
    assert report.summary == "rendered 1 pages at 375 px: 0 errors, 0 warnings"
    assert (tmp_path / "shots" / "375" / "index.png").stat().st_size > 0


@needs_browser
def test_text_spilling_out_of_a_fixed_box_is_an_error_with_a_crop(
    site: Path, tmp_path: Path
) -> None:
    box = '<div class="card" style="height:40px;width:200px;border:1px solid">'
    put(site, "a/index.html", page(box + "<p>one</p><p>two</p><p>three</p></div>"))
    report = run(site, tmp_path)
    [finding] = report.findings
    shot = tmp_path / "shots" / "375" / "a" / "index-1.png"
    assert (finding.page, finding.kind, finding.level, finding.selector) == (
        "a/index.html",
        "overflow",
        "error",
        "body > div.card",
    )
    assert "past the bottom" in finding.detail
    assert (Path(finding.shot), shot.stat().st_size > 0) == (shot, True)


@needs_browser
def test_overflow_that_is_hidden_scrolls_or_is_ignored_is_not_reported(
    site: Path, tmp_path: Path
) -> None:
    long = "<p>" + "word " * 200 + "</p>"
    put(
        site,
        "index.html",
        page(
            f'<div style="height:40px;overflow:auto">{long}</div>'
            f'<div style="height:40px;overflow:hidden">{long}</div>'
            f'<div data-deedum-ignore style="height:40px">{long}</div>'
        ),
    )
    assert run(site, tmp_path).findings == []


@needs_browser
def test_a_page_wider_than_the_phone_names_the_wide_element(
    site: Path, tmp_path: Path
) -> None:
    put(
        site,
        "index.html",
        page('<table id="prices" style="width:600px"><tr><td>x</td></tr></table>'),
    )
    report = run(site, tmp_path, widths=(375, 1280))
    assert kinds(report) == [("index.html", "page-scroll", 375)]
    assert "600 px wide in a 375 px viewport" in report.findings[0].detail
    assert report.findings[0].selector == "#prices"


@needs_browser
def test_text_on_top_of_text_is_a_warning(site: Path, tmp_path: Path) -> None:
    put(
        site,
        "index.html",
        page(
            '<p style="position:absolute;top:10px;left:10px">Over here</p>'
            '<p style="position:absolute;top:12px;left:14px">And here</p>'
        ),
    )
    [finding] = run(site, tmp_path).findings
    assert (finding.kind, finding.level) == ("overlap", "warning")


@needs_browser
def test_text_in_a_closed_details_does_not_overlap(site: Path, tmp_path: Path) -> None:
    put(
        site,
        "index.html",
        page(
            "<details><summary>More</summary><p>Hidden text</p></details><p>After</p>"
        ),
    )
    assert run(site, tmp_path).findings == []


@needs_browser
def test_broken_image_script_error_and_missing_file_are_errors(
    site: Path, tmp_path: Path
) -> None:
    put(
        site,
        "index.html",
        page('<img src="/gone.png" alt=""><script>nope()</script>'),
    )
    found = {(f.kind, f.level) for f in run(site, tmp_path).findings}
    assert found == {
        ("broken-image", "error"),
        ("request-failed", "error"),
        ("script-error", "error"),
    }


@needs_browser
def test_base_path_widths_and_only(site: Path, tmp_path: Path) -> None:
    put(site, "index.html", page("<p>home</p>"))
    put(site, "blog/one/index.html", page('<div style="width:900px">wide</div>'))
    report = check_layout(
        site, DEMO, widths=(1280, 375), only=["blog/*"], shots=tmp_path / "s"
    )
    assert report.pages == 1
    assert report.widths == (375, 1280)
    assert kinds(report) == [("blog/one/index.html", "page-scroll", 375)]


@needs_browser
def test_cli_prints_findings_shots_and_exits_1(site: Path, tmp_path: Path) -> None:
    put(site, "index.html", page('<div style="width:900px">wide</div>'))
    shots = tmp_path / "shots"
    result = CliRunner().invoke(app, ["layout", str(site), "--shots", str(shots)])
    assert result.exit_code == 1
    assert result.stdout.splitlines()[-2:] == [
        f"shots {shots}",
        "rendered 1 pages at 375 px: 1 errors, 0 warnings",
    ]


def test_the_same_finding_on_many_pages_is_one_line(tmp_path: Path) -> None:
    crop = tmp_path / "x.png"
    repeated = [
        LayoutFinding(name, 375, "error", "overflow", "footer p", "d")
        for name in ("a.html", "b.html", "c.html")
    ]
    once = LayoutFinding("a.html", 375, "warning", "overlap", "h1", "o", str(crop))
    report = LayoutReport(3, (375,), tmp_path, [*repeated, once])
    assert report.lines == [
        "error a.html @375: overflow footer p: d (and 2 more pages)",
        f"warning a.html @375: overlap h1: o [shot {crop}]",
    ]
    assert (report.errors, report.warnings) == (3, 1)


def test_shot_paths_mirror_the_page(tmp_path: Path) -> None:
    assert shot_path(tmp_path, 375, "blog/a/index.html") == (
        tmp_path / "375" / "blog" / "a" / "index.png"
    )
    assert shot_path(tmp_path, 375, "404.html", 2) == tmp_path / "375" / "404-2.png"


def test_clip_pads_and_stays_inside_the_page() -> None:
    box = {"x": 10.0, "y": 5000.0, "width": 50.0, "height": 9000.0}
    assert clip(box, 40.0, 20000.0) == {
        "x": 0.0,
        "y": 4976.0,
        "width": 40.0,
        "height": 1600.0,
    }


def test_prepare_shots_clears_its_own_folder_but_refuses_a_foreign_one(
    tmp_path: Path,
) -> None:
    shots = tmp_path / "shots"
    prepare_shots(shots)
    (shots / "old.png").write_bytes(b"x")
    prepare_shots(shots)
    assert sorted(p.name for p in shots.iterdir()) == [MARKER]
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "notes.txt").write_text("keep")
    with pytest.raises(ConfigError, match="not made by deedum"):
        prepare_shots(mine)
    assert (mine / "notes.txt").read_text() == "keep"


def test_a_missing_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="is not a folder"):
        check_layout(tmp_path / "nope", ROOT)


def test_a_browser_that_cannot_start_names_what_to_install(
    site: Path, tmp_path: Path
) -> None:
    @contextmanager
    def broken() -> Generator[None]:
        raise DeedumError(  # noqa: TRY003
            "cannot start Chromium", hint="uv run playwright install chromium"
        )
        yield

    put(site, "index.html", page("x"))
    with pytest.raises(DeedumError) as caught:
        check_layout(site, ROOT, shots=tmp_path / "s", browser=broken)
    assert caught.value.hint == "uv run playwright install chromium"


def test_shrink_scales_wide_shots_down_and_leaves_narrow_ones(tmp_path: Path) -> None:
    wide, narrow = tmp_path / "wide.png", tmp_path / "narrow.png"
    Image.new("RGB", (1280, 640)).save(wide)
    Image.new("RGB", (300, 900)).save(narrow)
    shrink(wide, 400)
    shrink(narrow, 400)
    sizes = [Image.open(p).size for p in (wide, narrow)]
    assert sizes == [(400, 200), (300, 900)]


def test_overview_says_which_widths_are_scaled(tmp_path: Path) -> None:
    report = LayoutReport(1, (375, 1280), tmp_path, shot_width=400)
    assert report.overview == f"shots {tmp_path} (1280 px shown at 400 px)"
    assert LayoutReport(1, (375,), tmp_path).overview == f"shots {tmp_path}"


@pytest.mark.parametrize("given", ["about/", "/about/", "about", "about/index.html"])
def test_page_rel_accepts_urls_and_files(site: Path, given: str) -> None:
    put(site, "about/index.html", page("x"))
    assert page_rel(site, given) == "about/index.html"


def test_page_rel_refuses_a_page_that_is_not_built(site: Path) -> None:
    put(site, "index.html", page("x"))
    assert page_rel(site, HOME) == "index.html"
    with pytest.raises(ConfigError, match="no page 'nope/'"):
        page_rel(site, "nope/")


@needs_browser
def test_layout_scales_page_shots_to_the_shot_width(site: Path, tmp_path: Path) -> None:
    put(site, "index.html", page("<p>hi</p>"))
    run(site, tmp_path, widths=(1280,), shot_width=320)
    assert Image.open(tmp_path / "shots" / "1280" / "index.png").width == 320


@needs_browser
def test_shot_zooms_on_an_element_region_or_page(site: Path, tmp_path: Path) -> None:
    box = '<div id="card" style="width:150px;height:60px;margin:20px">card</div>'
    put(site, "about/index.html", page(box))
    shots = tmp_path / "shots"
    element = zoom(site, ROOT, "about/", selector="#card", scale=2, shots=shots)
    region = zoom(site, ROOT, "about/", region=(0, 0, 100, 50), shots=shots)
    whole = zoom(site, ROOT, "about/index.html", width=500, shots=shots)
    assert [Image.open(p).size for p in (element, region)] == [(300, 120), (100, 50)]
    assert Image.open(whole).width == 500
    assert (element.name, region.name) == ("index-1.png", "index-2.png")


@needs_browser
def test_shot_cli_refuses_an_unknown_selector(site: Path, tmp_path: Path) -> None:
    put(site, "index.html", page("x"))
    args = ["shot", HOME, "--dir", str(site), "--shots", str(tmp_path / "s")]
    result = CliRunner().invoke(app, [*args, "-s", ".nope"])
    assert (result.exit_code, "no element matches" in result.stderr) == (2, True)


def test_shot_cli_checks_clip_and_selector(site: Path) -> None:
    put(site, "index.html", page("x"))
    base = ["shot", HOME, "--dir", str(site)]
    bad_clip = CliRunner().invoke(app, [*base, "--clip", "1,2,3"])
    both = CliRunner().invoke(app, [*base, "--clip", "0,0,1,1", "-s", "p"])
    assert "X,Y,WIDTH,HEIGHT" in bad_clip.stderr
    assert "not both" in both.stderr


def png(folder: Path, rel: str, size: tuple[int, int]) -> None:
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (120, 160, 90)).save(path)


@needs_browser
def test_a_small_photo_blown_up_is_an_upscaled_image(
    site: Path, tmp_path: Path
) -> None:
    png(site, "small.png", (200, 100))
    png(site, "big.png", (1600, 800))
    body = (
        '<img src="/small.png" style="width:800px;height:400px">'
        '<img src="/big.png" style="width:800px;height:400px">'
    )
    put(site, "index.html", page(body))
    report = run(site, tmp_path, widths=(1280,))
    found = [(f.kind, f.detail.split(":")[0]) for f in report.findings]
    assert found == [("upscaled-image", "/small.png")]
    assert report.findings[0].level == "warning"
    assert "4.0x enlarged" in report.findings[0].detail
    assert Path(report.findings[0].shot).is_file()


@needs_browser
def test_a_wide_band_of_a_tall_photo_is_a_cropped_image(
    site: Path, tmp_path: Path
) -> None:
    png(site, "tall.png", (1600, 1600))
    png(site, "wide.png", (2400, 800))
    hero = "height:300px;background:center/cover no-repeat url('/{}')"
    body = (
        f'<div class="hero" style="{hero.format("tall.png")}"></div>'
        f'<div class="wide" style="{hero.format("wide.png")}"></div>'
    )
    put(site, "index.html", page(body))
    report = run(site, tmp_path, widths=(1200,))
    found = [(f.kind, f.selector) for f in report.findings]
    assert found == [("cropped-image", "body > div.hero:nth-of-type(1)")]
    assert "shows 25% of the 1600x1600 px image" in report.findings[0].detail


@needs_browser
def test_icons_svgs_and_tiled_backgrounds_are_not_photos(
    site: Path, tmp_path: Path
) -> None:
    png(site, "dot.png", (8, 8))
    put(
        site,
        "logo.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>',
    )
    body = (
        '<img src="/dot.png" style="width:32px;height:32px">'
        '<img src="/logo.svg" style="width:400px;height:400px">'
        "<div style=\"height:200px;background:url('/dot.png')\"></div>"
        '<img data-deedum-ignore src="/dot.png" style="width:300px;height:300px">'
    )
    put(site, "index.html", page(body))
    assert run(site, tmp_path, widths=(1280,)).findings == []


@needs_browser
def test_shot_image_shoots_every_use_on_every_page_and_width(
    site: Path, tmp_path: Path
) -> None:
    png(site, "images/horse.png", (900, 600))
    style = "height:200px;background:center/cover url('/images/horse.png')"
    hero = f'<div style="{style}"></div>'
    card = '<img src="/images/horse.png" style="width:300px">'
    put(site, "index.html", page(card))
    put(site, "about/index.html", page(hero + card))
    put(site, "contact/index.html", page("<p>no horse</p>"))
    paths = shoot_image(
        site, ROOT, "horse.png", widths=(1280, 375), shots=tmp_path / "shots"
    )
    names = [p.relative_to(tmp_path / "shots").as_posix() for p in paths]
    assert names == [
        "zoom/375/index-1.png",
        "zoom/375/about/index-1.png",
        "zoom/375/about/index-2.png",
        "zoom/1280/index-1.png",
        "zoom/1280/about/index-1.png",
        "zoom/1280/about/index-2.png",
    ]
    assert Image.open(paths[1]).size == (375, 200)


def test_shot_cli_takes_a_page_or_an_image(site: Path, tmp_path: Path) -> None:
    put(site, "index.html", page("x"))
    base = ["shot", "--dir", str(site)]
    neither = CliRunner().invoke(app, base)
    both = CliRunner().invoke(app, [*base, HOME, "--image", "a.jpg"])
    image_and_selector = CliRunner().invoke(app, [*base, "--image", "a.jpg", "-s", "p"])
    unused = CliRunner().invoke(app, [*base, "--image", "nowhere.jpg"])
    assert "one of them" in neither.stderr
    assert "one of them" in both.stderr
    assert "drop --selector" in image_and_selector.stderr
    assert "no page" in unused.stderr
