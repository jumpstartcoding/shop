import pytest
from conftest import jpeg


def search(c, **params):
    r = c.get("/api/public/catalog/parts", params=params)
    assert r.status_code == 200, r.text
    return [p["name"] for p in r.json()["items"]]


@pytest.fixture
def shelf(make_part, owner):
    cat = owner.post("/api/categories", json={"name": "Brakes"}).json()["id"]
    make_part(name="Front brake pads", brand="Brembo", part_number="P28-078N", category_id=cat,
              cross_numbers=["45022-TBA-A00"], price_cents=5499)  # fmt: skip
    make_part(name="Alternator", brand="Denso", part_number="210-1191", stock=0, price_cents=18995,
              fitments=[{"year_from": 2012, "year_to": 2017, "make": "toyota", "model": "Camry", "engine": "2.5L"}])  # fmt: skip
    make_part(name="Wiper fluid", universal=True, fitments=[], price_cents=499)
    make_part(name="Secret draft", status="draft")


def test_search_by_words_number_and_vehicle(shelf, anon):
    assert search(anon, q="brake") == ["Front brake pads"]
    assert search(anon, q="honda brake pad") == ["Front brake pads"]
    assert search(anon, q="45022 tba a00") == ["Front brake pads"]  # interchange number, spaced
    assert search(anon, q="p28078") == ["Front brake pads"]  # start of a number
    assert search(anon, q="2016 civic brake") == ["Front brake pads"]
    assert search(anon, q="2022 civic brake") == []
    assert search(anon, q="P00001") == ["Front brake pads"]  # SKU
    assert set(search(anon, year=2016, make="Honda", model="civic")) == {
        "Front brake pads",
        "Wiper fluid",
    }
    assert set(search(anon, year=2014, make="Toyota", model="Camry", engine="2.5L")) == {
        "Alternator",
        "Wiper fluid",
    }
    assert search(anon, year=2014, make="Toyota", model="Camry", engine="3.5L") == ["Wiper fluid"]
    assert search(anon, q="' OR 1=1 --") == []
    assert (
        search(anon, q="%") != [] and search(anon, q="&|!:*") != []
    )  # nothing searchable: everything


def test_drafts_and_costs_stay_private(shelf, anon):
    assert "Secret draft" not in search(anon)
    assert anon.get("/api/public/catalog/parts/secret-draft").status_code == 404
    part = anon.get("/api/public/catalog/parts/brembo-front-brake-pads-p28-078n")
    assert part.status_code == 200
    assert not [
        k for k in part.json() if "cost" in k or k in ("bin", "vendor_id", "on_hand", "reorder_at")
    ]


def test_filters_facets_and_sort(shelf, anon):
    assert search(anon, sort="price_low") == ["Wiper fluid", "Front brake pads", "Alternator"]
    assert search(anon)[-1] == "Alternator"  # sold out goes last
    assert "Alternator" not in search(anon, in_stock=True)
    assert search(anon, brand="Denso") == ["Alternator"]
    assert search(anon, category="brakes") == ["Front brake pads"]
    assert search(anon, max_cents=1000) == ["Wiper fluid"]
    facets = anon.get("/api/public/catalog/parts").json()["facets"]
    assert facets["categories"] == [{"value": "brakes", "label": "Brakes", "count": 1}]
    assert {b["value"] for b in facets["brands"]} == {"Brembo", "Denso"}


def test_vehicle_lists_come_from_our_parts(shelf, anon):
    get = lambda **p: anon.get("/api/public/catalog/vehicles", params=p).json()  # noqa: E731
    assert get() == [2018, 2017, 2016, 2015, 2014, 2013, 2012]
    assert get(year=2016) == ["Honda", "Toyota"]
    assert get(year=2016, make="Toyota") == ["Camry"]
    assert get(year=2016, make="Toyota", model="Camry") == ["2.5L"]


def test_home(shelf, anon):
    home = anon.get("/api/public/catalog/home").json()
    assert home["categories"][0]["name"] == "Brakes"
    assert "Alternator" not in [p["name"] for p in home["newest"]]


def test_part_editing(owner, make_part):
    part = make_part(part_number="A1", cross_numbers=["B-2"])
    url = f"/api/parts/{part['id']}"
    edit = {"name": "Better pads", "price_cents": 6000, "status": "active", "part_number": "B2",
            "fitments": [{"year_from": 2019, "year_to": 2020, "make": "vw", "model": "Golf"}], "bin": "C-3"}  # fmt: skip
    r = owner.put(url, json=edit)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["slug"] == part["slug"]  # links keep working
    assert (got["part_number"], got["cross_numbers"]) == ("B2", [])
    assert got["fitments"][0]["make"] == "Volkswagen" and len(got["fitments"]) == 1
    assert (got["bin"], got["sku"]) == ("C-3", part["sku"])


def test_part_rules(owner, make_part):
    assert owner.post("/api/parts", json={"name": "Free", "status": "active"}).status_code == 422
    make_part(sku="DUP-1")
    r = owner.post("/api/parts", json={"name": "Other", "sku": "dup-1"})
    assert r.status_code == 409 and "SKU" in r.json()["error"]["message"]
    a, b = make_part(name="Same name"), make_part(name="Same name")
    assert a["slug"] != b["slug"]


def test_photos(owner, make_part, anon):
    pid = make_part()["id"]
    send = lambda data, kind="image/jpeg": owner.post(  # noqa: E731
        f"/api/parts/{pid}/photos", content=data, headers={"content-type": kind}
    )
    first, second = send(jpeg()).json(), send(jpeg()).json()
    assert anon.get(first["url"]).headers["content-type"] == "image/jpeg"
    assert send(b"not a photo").status_code == 422 or send(b"not a photo").status_code == 400
    assert send(b"<svg/>", "image/svg+xml").status_code in (400, 422)
    owner.put(f"/api/parts/{pid}/photos", json={"photo_ids": [second["id"]]})
    assert [p["id"] for p in owner.get(f"/api/parts/{pid}").json()["photos"]] == [second["id"]]
    assert anon.get("/media/../../etc/passwd").status_code == 404


CSV = """sku,name,brand,part number,cross_numbers,category,condition,status,price,cost,quantity,weight_lb,fits,color
B1,Pads,Brembo,P28,"X-1; X-2",Brakes,new,active,54.99,20,6,4.5,2015-2018 Honda Civic,red
B2,Rotor,,R9,,Brakes,used,active,"$1,048.75",10.50,1,17,,
"""


def test_import(owner, anon):
    go = lambda text, dry: owner.post(
        "/api/parts/import", json={"csv": text, "dry_run": dry}
    ).json()  # noqa: E731
    dry = go(CSV, True)
    assert (dry["created"], dry["errors"], dry["saved"]) == (2, [], False)
    assert dry["ignored_columns"] == ["color"]
    assert search(anon) == []
    assert go(CSV, False)["saved"]
    parts = {p["sku"]: p for p in owner.get("/api/parts").json()["items"]}
    assert parts["B2"]["price_cents"] == 104875 and parts["B1"]["on_hand"] == 6
    assert parts["B1"]["average_cost_cents"] == 2000

    # A second file changes only the columns it has, and never adds the stock again.
    again = go("sku,price,quantity\nB1,60,6\n", False)
    assert (again["created"], again["updated"]) == (0, 1)
    one = owner.get(f"/api/parts/{parts['B1']['id']}").json()
    assert (one["price_cents"], one["on_hand"], one["name"]) == (6000, 6, "Pads")
    assert one["cross_numbers"] == ["X-1", "X-2"] and len(one["fitments"]) == 1


def test_import_is_all_or_nothing(owner, anon):
    bad = "sku,name,status,price,fits\nA,Good,active,5,\nB,Bad,active,abc,\nC,Worse,active,5,Civic\n,,,,\nD,,active,1,\n"
    r = owner.post("/api/parts/import", json={"csv": bad, "dry_run": False}).json()
    assert [e["row"] for e in r["errors"]] == [3, 4, 6]
    assert not r["saved"] and search(anon) == []


def test_export_round_trip_and_formula_safety(owner, make_part):
    make_part(name="=cmd()", brand="+x", part_number="N1")
    text = owner.get("/api/parts/export.csv").text
    assert "'=cmd()" in text and "'+x" in text and "2015-2018 Honda Civic" in text


def test_vin(anon):
    from app.core import vin

    vin.set_fetcher(
        lambda url: {
            "Results": [
                {"ModelYear": "2016", "Make": "HONDA", "Model": "Civic", "DisplacementL": "2.0"}
            ]
        }
    )
    try:
        r = anon.get("/api/public/vin/2hgfc2f59gh500001")
        assert r.json() == {
            "year": 2016,
            "make": "Honda",
            "model": "Civic",
            "trim": None,
            "engine": "2.0L",
        }
        assert anon.get("/api/public/vin/SHORT").status_code == 422
    finally:
        vin.set_fetcher(None)


def test_categories(owner, make_part):
    c = owner.post("/api/categories", json={"name": "Brakes"}).json()
    assert owner.post("/api/categories", json={"name": "brakes"}).status_code == 409
    part = make_part(category_id=c["id"])
    assert (
        owner.put(f"/api/categories/{c['id']}", json={"name": "Stopping power"}).status_code == 204
    )
    assert search(owner, q="stopping") == ["Brake pads"]  # search follows the new name
    owner.delete(f"/api/categories/{c['id']}")
    assert owner.get(f"/api/parts/{part['id']}").json()["category"] is None


def test_low_stock_list(owner, make_part):
    make_part(name="Low", stock=2, reorder_at=3)
    make_part(name="Plenty", stock=9, reorder_at=3)
    assert [p["name"] for p in owner.get("/api/parts?stock=low").json()["items"]] == ["Low"]
    row = owner.get("/api/reports/reorder").json()[0]
    assert (row["name"], row["available"], row["sold_90_days"]) == ("Low", 2, 0)


def test_product_page_html(anon, owner, make_part):
    part = make_part(
        name="Pads </script><script>alert(1)</script>", brand="Brembo", part_number="P1"
    )
    r = anon.get(f"/parts/{part['slug']}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<script>alert(1)" not in r.text
    assert "application/ld+json" in r.text and '"price":"50.00"' in r.text
    assert "2015-2018 Honda Civic" in r.text and "s-maxage" in r.headers["cache-control"]
    gone = anon.get("/parts/nothing-here")
    assert gone.status_code == 404 and "noindex" in gone.text
    assert f"/parts/{part['slug']}</loc>" in anon.get("/sitemap.xml").text
    assert "Disallow: /admin" in anon.get("/robots.txt").text
