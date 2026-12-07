import re

from leltariv_server.services.label_pdf import label_sheet_pdf


def page_count(pdf: bytes) -> int:
    # pypdf nincs: a (?!s) a /Pages gyűjtőt zárja ki, így csak a lapok számítanak
    return len(re.findall(rb"/Type /Page(?!s)", pdf))


def labels(count: int) -> list[tuple[str, str]]:
    return [(f"9262{index:06d}", f"Eszköz {index}") for index in range(1, count + 1)]


def test_output_is_pdf() -> None:
    assert label_sheet_pdf(labels(1)).startswith(b"%PDF")


def test_24_labels_fit_on_one_page() -> None:
    assert page_count(label_sheet_pdf(labels(1))) == 1
    assert page_count(label_sheet_pdf(labels(24))) == 1
    assert page_count(label_sheet_pdf(labels(25))) == 2


def test_hungarian_long_accents_do_not_fail() -> None:
    pdf = label_sheet_pdf([("9262000001", "Hőlégfúvó, gyűjtőedénnyel és nagyon hosszú névvel")])
    assert page_count(pdf) == 1
