"""Unit tests for QR code generation skipping is_other points."""

from pathlib import Path

from scripts.generate_qr import build_entry_url, generate_all_qrs, load_qr_points


def test_generate_qr_skips_is_other_points(tmp_path: Path):
    csv_path = tmp_path / "points.csv"
    csv_path.write_text(
        "# TODO: replace with real GPS coordinates\n"
        "area_name,name,latitude,longitude,is_other,active\n"
        "BMSIT&M Campus,Canteen,13.1342,77.5681,0,1\n"
        "BMSIT&M Campus,Hostel,13.1349,77.5688,0,1\n"
        "BMSIT&M Campus,Other (enter manually),,,1,1\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "qr"
    base_url = "https://campus.example.org/"
    points = load_qr_points(points_csv=csv_path, base_url=base_url)

    assert len(points) == 2
    assert all("Other" not in pt.name for pt in points)
    assert points[0].url == build_entry_url(base_url, 1)
    assert points[0].url == "https://campus.example.org/Add_Entry?point=1"

    result = generate_all_qrs(points_csv=csv_path, base_url=base_url, output_dir=out_dir)
    assert len(result["png_paths"]) == 2
    for png in result["png_paths"]:
        assert png.exists() and png.stat().st_size > 0
    assert result["pdf_path"].exists() and result["pdf_path"].stat().st_size > 0
