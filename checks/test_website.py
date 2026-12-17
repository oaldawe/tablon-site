"""Static checks for the proposed 6ablon.app document root. No network needed."""

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "website"


class Tags(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.tags = []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def all(self, tag):
        return [attrs for key, attrs in self.tags if key == tag]


PAGES = {p: Tags(p) for p in SITE.rglob("*.html")}


class Website(unittest.TestCase):
    def test_static_policy(self):
        self.assertEqual(len(PAGES), 5)
        for path, doc in PAGES.items():
            for name, attrs in doc.tags:
                self.assertNotIn(
                    name,
                    ("script", "form", "iframe", "object", "embed", "base", "style"),
                )
                self.assertFalse(
                    any(a.startswith("on") or a == "style" for a in attrs), path
                )
            meta = doc.all("meta")
            csp = next(
                m["content"]
                for m in meta
                if m.get("http-equiv") == "Content-Security-Policy"
            )
            rules = {item.strip() for item in csp.split(";")}
            for rule in (
                "default-src 'none'",
                "script-src 'none'",
                "connect-src 'none'",
                "form-action 'none'",
                "base-uri 'none'",
                "style-src 'self'",
                "img-src 'self'",
                "font-src 'self'",
            ):
                self.assertIn(rule, rules)
            self.assertTrue(
                any(
                    m.get("name") == "referrer" and m["content"] == "no-referrer"
                    for m in meta
                )
            )

    def test_links_and_resources(self):
        for page, doc in PAGES.items():
            for tag, attrs in doc.tags:
                ref = attrs.get("href") or attrs.get("src")
                if not ref:
                    continue
                url = urlsplit(ref)
                if url.scheme or url.netloc:
                    if tag == "link":
                        self.assertIn(attrs["rel"], ("canonical", "alternate"))
                        self.assertEqual(
                            (url.scheme, url.netloc), ("https", "6ablon.app")
                        )
                    else:
                        self.assertEqual(tag, "a")
                        self.assertIn(
                            ref,
                            (
                                "mailto:support@6ablon.app",
                                "https://maps.google.com/help/terms_maps/",
                                "https://policies.google.com/privacy",
                            ),
                        )
                    continue
                dest = (page.parent / url.path).resolve() if url.path else page
                self.assertIn(SITE, dest.parents)
                self.assertTrue(dest.is_file(), ref)
                if url.fragment:
                    self.assertIn(
                        url.fragment, {a.get("id") for _, a in PAGES[dest].tags}
                    )
            ids = [a["id"] for _, a in doc.tags if "id" in a]
            self.assertEqual(len(ids), len(set(ids)))
            for label in doc.all("label"):
                self.assertIn(label["for"], ids)
        css = (SITE / "assets/web.css").read_text()
        self.assertNotIn("@import", css)
        for path in re.findall(r"url\((.*?)\)", css):
            self.assertRegex(path, r"^(?:fonts/)?[a-z.-]+[a-z0-9]$")
            self.assertTrue((SITE / "assets" / path).is_file())

    def test_localized_gallery(self):
        for lang, direction, page in (
            ("ar", "rtl", "index.html"),
            ("en", "ltr", "en/index.html"),
        ):
            doc = PAGES[SITE / page]
            self.assertEqual(doc.all("html"), [{"lang": lang, "dir": direction}])
            shots = [img for img in doc.all("img") if img["src"].endswith(".webp")]
            expected = {
                f"{device}-{lang}-{n}.webp"
                for device in ("ios", "android")
                for n in range(6)
            }
            self.assertEqual(len(shots), 13)
            self.assertEqual({Path(i["src"]).name for i in shots}, expected)
            self.assertTrue(all(i["alt"] and i["height"] and i["width"] for i in shots))
            self.assertEqual(
                {
                    Path(a["href"]).name
                    for a in doc.all("a")
                    if a["href"].endswith(".webp")
                },
                expected,
            )
            share = next(
                m["content"] for m in doc.all("meta") if m.get("property") == "og:image"
            )
            self.assertEqual(share, f"https://6ablon.app/assets/share-{lang}.jpg")
            self.assertTrue((SITE / urlsplit(share).path.lstrip("/")).is_file())

    def test_legal_text_parity(self):
        for name in ("terms.html", "privacy.html", "delete-account.html"):

            def sections(folder):
                return re.findall(
                    r"<section [^>]*>.*?</section>", (folder / name).read_text(), re.S
                )

            self.assertEqual(len(sections(ROOT)), 2)
            self.assertEqual(sections(ROOT), sections(SITE), name)

    def test_shared_device_and_local_photos(self):
        policy = (SITE / "privacy.html").read_text()
        for text in ("بالحساب نفسه لفتحها", "نسخة طبلون المحلية فقط",
                     "the same account to reopen", "only Tablon’s local copy"):
            self.assertIn(text, policy)
            self.assertIn(text, (ROOT / "privacy.html").read_text())

    def test_policy_and_contact(self):
        doc = (SITE / "privacy.html").read_text()
        self.assertIn("لا يتوفر خيار حفظ المرفقات مباشرة في iCloud", doc)
        self.assertIn("does not offer direct attachment storage in iCloud", doc)
        self.assertIn("النقل بين الأجهزة", doc)
        self.assertIn("automatic backups and device transfers", doc)
        for selector in (
            "RevenueCat",
            "Google Places",
            "Supabase",
            "Cloudflare",
            "GitHub Pages",
            "CarPlay",
            "Android Auto",
            "iCloud",
            "TestFlight",
        ):
            self.assertTrue(
                all(
                    selector in section
                    for section in re.findall(
                        r"<section [^>]+>(.*?)</section>", doc, re.S
                    )
                ),
                selector,
            )
        for phrase in (
            "موقوفة افتراضيًا",
            "off by default",
            "خمس دقائق",
            "five-minute",
            "لا يلغي حذف الحساب",
            "does not cancel",
            "مسودة",
            "Not yet in effect",
        ):
            self.assertIn(phrase, doc)
        self.assertIn("مزامنة", doc)
        for page in PAGES:
            content = page.read_text()
            links = content.count('href="mailto:')
            self.assertEqual(links, content.count("<!--email_off-->"))
            self.assertEqual(links, content.count("<!--/email_off-->"))
        for name in ("privacy", "delete-account"):
            doc = (SITE / (name + ".html")).read_text()
            sections = re.findall(r"<section [^>]+>(.*?)</section>", doc, re.S)
            self.assertEqual(len(sections), 2)
            for tag in ["h2", "p", "li"]:
                self.assertGreater(sections[0].count("<" + tag + ">"), 0)
                self.assertEqual(
                    sections[0].count("<" + tag + ">"),
                    sections[1].count("<" + tag + ">"),
                )
            self.assertIn('id="english"', doc)

    def test_sitemap(self):
        urls = ElementTree.parse(SITE / "sitemap.xml").findall(".//{*}loc")
        expected = {
            "https://6ablon.app/" + str(p.relative_to(SITE)).removesuffix("index.html")
            for p in PAGES
        }
        self.assertEqual({node.text for node in urls}, expected)


if __name__ == "__main__":
    unittest.main()
