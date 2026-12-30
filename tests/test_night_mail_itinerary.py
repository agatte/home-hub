"""Offline Night Mail import checks. All fixtures live in memory."""
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.services.pc_agent import night_mail_itinerary as itinerary
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def hotel(city="DAYTON OH", a="Mon, 1/4/2027", z="Wed, 1/6/2027", status="Confirmed"):
    return "\n".join([
        f"{city} 12345-7890", "Private detail", "Private detail",
        f"Check-In Date: {a} Check-Out Date: {z}",
        "Cancel by noon", "Confirmation private-123",
        f"Status: {status}   Add hotel",
    ])


def document(*pages):
    """Use a real text PDF through the same vendored reader as production."""
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        lines = ["BT /F1 10 Tf 15 TL 20 755 Td"]
        lines.extend(f"<{s.encode('ascii').hex()}> Tj T*" for s in text.splitlines())
        stream = DecodedStreamObject()
        stream.set_data(("\n".join(lines) + "\nET\n").encode("ascii"))
        page[NameObject("/Contents")] = stream
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def item(*pages, name="private booking", data=None, symlink=False):
    payload = document(*pages) if data is None else data
    return SimpleNamespace(stem=name, suffix=".PDF", is_symlink=lambda: symlink,
                           is_file=lambda: True, open=lambda mode: io.BytesIO(payload))


def scan(*files):
    with patch.object(Path, "iterdir", return_value=files):
        return itinerary.scan(Path("fictional"))


class ImportTests(unittest.TestCase):
    def test_only_the_lodging_survives(self):
        contents = "Rental car\nDETROIT MI 12345\n" + hotel() + "\nPrivate booking number"
        result = scan(item(contents))
        self.assertEqual(set(result), {"files", "stays", "held", "warnings"})
        self.assertEqual((result["files"], result["warnings"], result["held"]), (1, [], []))
        row, = result["stays"]
        self.assertRegex(row["source"], r"^[0-9a-f]{24}$")
        self.assertEqual(row, {"city": "Dayton, OH", "a": "2027-01-04", "z": "2027-01-06",
                               "source": row["source"], "flight": False})
        self.assertNotRegex(json.dumps(result).lower(), "private|detroit|12345-7890")

    def test_duplicate_pages_split_sections_and_flight(self):
        one = hotel()
        two = hotel("SOUTH BEND IN", "1/6/2027", "1/7/2027")
        airline = "Status: Confirmed  Add flight"
        complete = "\n".join((one, two, airline))
        split = item(one, "\n".join(two.splitlines()[:4]),
                     "\n".join(two.splitlines()[4:]) + "\n" + airline)
        r = scan(item(complete, complete), split, item(complete, name="new name"))
        self.assertEqual((r["files"], r["warnings"]), (3, []))
        self.assertEqual([s["city"] for s in r["stays"]], ["Dayton, OH", "South Bend, IN"])
        self.assertEqual(len({s["source"] for s in r["stays"]}), 1)
        self.assertTrue(all(s["flight"] for s in r["stays"]))

    def test_label_variations(self):
        for sep in ["", "-", " ", "\u00ad", "\u2011"]:
            with self.subTest(sep=sep):
                parsed = itinerary._parse([hotel().replace("Check-", "Check" + sep)])
                self.assertEqual(parsed.warning, "")
                self.assertEqual(len(parsed.hotels), 1)

    def test_return_revision_retains_key_and_holds_both(self):
        original = item(hotel())
        revised = item(hotel(z="Thu, 1/7/2027"), name="other")
        key = scan(original)["stays"][0]["source"]
        self.assertEqual(scan(revised)["stays"][0]["source"], key)
        r = scan(original, revised)
        self.assertEqual(r, scan(revised, original))
        self.assertEqual((r["held"], r["stays"]), ([key], []))
        self.assertTrue(r["warnings"])

    def test_identifiable_cancellation_or_revision_holds_prior_copy(self):
        original = item(hotel())
        key = scan(original)["stays"][0]["source"]
        for changed in [item(hotel(status="Canceled")), item(hotel(status="Cancelled")),
                        item("REVISED\n" + hotel()), item(hotel(), name="revision_2"),
                        item(hotel(), name="Itinerary-cancelled"), item(hotel(status="Pending"))]:
            with self.subTest():
                r = scan(changed, original)
                self.assertEqual((r["held"], r["stays"]), ([key], []))
                self.assertTrue(r["warnings"])

    def test_new_anchor_overlap_preserves_unrelated_trip(self):
        one, two = item(hotel()), item(hotel("COLUMBUS OH", "1/5/2027", "1/7/2027"))
        third = item(hotel("TOLEDO OH", "1/7/2027", "1/10/2027"))
        r = scan(one, two, third)
        self.assertEqual(len(r["held"]), 2)
        self.assertEqual(r["stays"], scan(third)["stays"])
        self.assertTrue(r["warnings"])

    def test_malformed_partial_or_ambiguous_stays(self):
        for text in [
            hotel(a="1/6/2027"), hotel(a="1/7/2027"), hotel(a="2/30/2027"),
            hotel(a="Sun, 1/4/2027"), hotel(city="DAYTON ZZ"),
            hotel().replace("12345-7890", ""), hotel() + "\nStatus: Confirmed Add hotel",
            hotel() + "\n" + hotel("COLUMBUS OH"), hotel() + "\nStatus: Pending Add flight",
            hotel() + "\n" + hotel(a="unknown"), "No hotel booked",
        ]:
            with self.subTest(text=text):
                r = scan(item(text))
                self.assertFalse(r["stays"])
                self.assertTrue(r["warnings"])

    def test_textless_page_holds_entire_booking(self):
        # A scanned page can contain a revision or an additional hotel.
        r = scan(item(hotel(), ""))
        self.assertEqual(r["stays"], [])
        self.assertEqual(len(r["held"]), 1)
        self.assertTrue(r["warnings"])

    def test_unreadable_does_not_leak_or_erase_valid_records(self):
        good = item(hotel())
        r = scan(good, item(data=b"private file"), item(hotel(), symlink=True),
                 item("CANCELLATION"), SimpleNamespace(suffix=".txt"))
        self.assertEqual(r["files"], 4)
        self.assertEqual(r["stays"], scan(good)["stays"])
        self.assertTrue(r["warnings"])
        self.assertNotIn("private", json.dumps(r))
        with patch.object(itinerary, "PdfReader", side_effect=ValueError("private exception")):
            failed = scan(good)
            self.assertEqual(failed["stays"], [])
            self.assertNotIn("private", json.dumps(failed))
        self.assertEqual(scan(good)["warnings"], [])

    def test_unavailable_then_empty(self):
        with patch.object(Path, "iterdir", side_effect=PermissionError("private path")):
            r = itinerary.scan(Path("fictional"))
            self.assertTrue(r["warnings"])
            self.assertNotIn("private", json.dumps(r))
        self.assertEqual(scan(), {"files": 0, "stays": [], "held": [], "warnings": []})


if __name__ == "__main__":
    unittest.main()
