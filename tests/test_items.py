from fieldcheck.datasets.synergy import records_to_rows
from fieldcheck.items import Item, load_items
from fieldcheck.splits import stratified_split


def write(tmp_path, content):
    p = tmp_path / "items.csv"
    p.write_text(content, encoding="utf-8")
    return p


class TestLoadItems:
    def test_duplicate_columns_are_an_error(self, tmp_path):
        result = load_items(write(tmp_path, "id,text,label,label\nA,one,include,exclude\n"))
        assert not result.ok and "duplicate column(s): label" in result.errors[0]

    def test_extra_fields_are_an_error(self, tmp_path):
        result = load_items(write(tmp_path, "id,text,label\nA,one,include,surprise\nB,two,exclude\n"))
        assert not result.ok and "line 2: more fields" in result.errors[0]

    def test_windows_encoded_file_is_read_with_a_warning(self, tmp_path):
        p = tmp_path / "items.csv"
        p.write_bytes("id,text,label\nA,caf\u00e9 study,include\n".encode("cp1252"))
        result = load_items(p)
        assert result.ok and result.items[0].text == "caf\u00e9 study"
        assert any("isn't UTF-8" in w for w in result.warnings)

    def test_header_only_file_is_an_error(self, tmp_path):
        result = load_items(write(tmp_path, "id,text,label\n"))
        assert not result.ok and "no items" in result.errors[0]

    def test_accepts_label_aliases_and_keeps_metadata(self, tmp_path):
        p = write(tmp_path, "id,text,label,label_rater2,year\na,t1,Include,yes,2020\nb,t2,0,,2021\n")
        r = load_items(p, min_positives=1)
        assert r.ok
        assert r.items[0] == Item("a", "t1", "include", "include", {"year": "2020"})
        assert r.items[1].label == "exclude"
        assert r.items[1].label_rater2 is None

    def test_reports_every_problem_at_once(self, tmp_path):
        p = write(tmp_path, "id,text,label\na,t,include\na,t,include\n,t,exclude\nc,,exclude\nd,t,maybe\n")
        r = load_items(p)
        assert not r.ok
        joined = "\n".join(r.errors)
        assert "duplicate id 'a'" in joined
        assert "empty id" in joined
        assert "empty text" in joined
        assert "unrecognised label 'maybe'" in joined

    def test_missing_columns(self, tmp_path):
        r = load_items(write(tmp_path, "id,abstract\n1,x\n"))
        assert r.errors == ["missing required column(s): text, label"]

    def test_handles_excel_bom(self, tmp_path):
        p = tmp_path / "items.csv"
        p.write_bytes("id,text,label\na,t,include\n".encode("utf-8-sig"))
        assert load_items(p, min_positives=1).ok

    def test_warns_on_few_positives(self, tmp_path):
        r = load_items(write(tmp_path, "id,text,label\na,t,include\nb,t,exclude\n"))
        assert r.ok
        assert any("wide" in w for w in r.warnings)


class TestSplit:
    def items(self, n_pos, n_neg):
        return [Item(f"p{i}", "t", "include") for i in range(n_pos)] + [
            Item(f"n{i}", "t", "exclude") for i in range(n_neg)
        ]

    def test_stratified(self):
        dev, test = stratified_split(self.items(22, 79), dev_fraction=0.3)
        assert len(dev) == 31 and len(test) == 70  # 6.6 includes and 23.7 excludes, each rounded
        assert sum(i.label == "include" for i in dev) == 7

    def test_disjoint_and_complete(self):
        items = self.items(13, 57)
        dev, test = stratified_split(items)
        ids = [i.id for i in dev + test]
        assert sorted(ids) == sorted(i.id for i in items)
        assert len(set(ids)) == len(ids)

    def test_membership_never_changes(self):
        # Published test sets are cut by this split: neither a new version nor file order may move a record.
        items = self.items(10, 10)
        for order in (items, items[::-1]):
            dev, _ = stratified_split(order)
            assert {i.id for i in dev} == {"n0", "n5", "n6", "p1", "p5", "p7"}

    def test_seed_changes_membership(self):
        items = self.items(10, 40)
        assert stratified_split(items, seed="a")[0] != stratified_split(items, seed="b")[0]


def test_synergy_rows_use_abstract_stage_label():
    records = {
        "https://openalex.org/w2": {
            "doi": "https://doi.org/10.1/x",
            "title": " A title ",
            "abstract": "An abstract.",
            "publication_year": 2020,
            "language_fasttext": "en",
            "type": "article",
            "label_included": 0,
            "label_abstract_included": 1,
        },
        "https://openalex.org/w1": {"title": "t", "abstract": "a", "label_included": 0},
    }
    rows, skipped = records_to_rows(records)
    assert skipped == 1
    assert rows == [
        {
            "id": "W2",
            "text": "Title: A title\n\nAbstract: An abstract.",
            "label": "include",
            "label_fulltext": "exclude",
            "doi": "https://doi.org/10.1/x",
            "publication_year": 2020,
            "language": "en",
            "type": "article",
        }
    ]
