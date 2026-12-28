"""Offline publication-boundary tests. No real keys or account data."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import guard


class PublicationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.site = self.root / "artifact"
        self.source = self.root / "checkout"
        for base, names in [(self.site, guard.SITE), (self.source, guard.SOURCE)]:
            for name in names:
                path = base / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text("{}" if path.suffix == ".json" else "Public")
        self.payload = self.site / "data.json"

    def test_expected_manifest(self):
        (self.source / ".git").mkdir()
        self.assertEqual(guard.scan(self.site, "site"), len(guard.SITE))
        self.assertEqual(guard.scan(self.source, "source"), len(guard.SOURCE))
        with self.assertRaises(guard.Blocked):
            guard.scan(self.source, "site")
        self.payload.unlink()
        with self.assertRaises(guard.Blocked):
            guard.scan(self.site, "site")

    def test_unexpected_paths_and_links(self):
        for base, mode in [(self.source, "source"), (self.site, "site")]:
            for name in [".env", "leak.log", ".secrets", "decisions.sqlite3", "a.zip", "index.html.map"]:
                path = base / name
                path.touch()
                with self.assertRaises(guard.Blocked):
                    guard.scan(base, mode)
                path.unlink()
        outside = self.root / "outside"
        outside.write_text("{}")
        self.payload.unlink()
        self.payload.symlink_to(outside)
        with self.assertRaises(guard.Blocked):
            guard.scan(self.site, "site")
        self.payload.unlink()
        os.link(outside, self.payload)
        with self.assertRaises(guard.Blocked):
            guard.scan(self.site, "site")
        (self.source / ".git").symlink_to(self.root)
        with self.assertRaises(guard.Blocked):
            guard.scan(self.source, "source")

    def test_widget_is_for_display_only(self):
        for url in guard._DISPLAY:
            guard.inspect("web/app.js", ("const example='"+url+"';").encode())
            with self.assertRaises(guard.Blocked):
                guard.inspect("data.json", ('{"source":"'+url+'"}').encode())
            for suffix in ("other/", "?tracking=yes"):
                with self.assertRaises(guard.Blocked):
                    guard.inspect("web/app.js", (url+suffix).encode())
        html=(guard.Path(guard.__file__).parent/"web/index.html").read_text()
        self.assertIn("script-src 'self'",html)
        self.assertIn("connect-src 'self'",html)
        self.assertIn("frame-src "+next(x for x in guard._DISPLAY if 'single-quote' in x)+";",html)
        js=(guard.Path(guard.__file__).parent/"web/app.js").read_text()
        for url in guard._DISPLAY:
            self.assertEqual(js.count(url),1)
        self.assertIn("if(!desk&&location.protocol==='https:')",js)
        self.assertIn("frame.referrerPolicy='no-referrer'",js)
        self.assertIn("frame.setAttribute('sandbox'",js)
        self.assertNotIn("frame.contentWindow",js)
        self.assertNotIn("frame.contentDocument",js)
        self.assertIn("12-month price target · Scout model",js)
        self.assertIn("box('review-title',heading(book[t].name,1),ratingBadge(s,t))",js)
        self.assertIn("box('case-id',ticker(t),company,ratingBadge(s,t))",js)
        self.assertIn("'stock-rating is-'",js)

    def test_list_reuses_the_checked_quote_and_current_source_notes(self):
        js=(guard.Path(guard.__file__).parent/"web/app.js").read_text()
        self.assertIn("marketQuote(t,true)",js)
        self.assertIn("const quote=marketQuote(t);",js)
        self.assertEqual(js.count("el('iframe')"),1)
        self.assertIn("frame.loading='lazy'",js)
        self.assertIn("data.notebook?.[t]?.cik!==listing[0]",js)
        self.assertIn("checks[t]!=='checked'",js)
        self.assertNotIn("Google News",js)
        self.assertNotIn("EV/EBITDA",js)

    def test_ai_and_companies_share_verified_decisions_and_rows(self):
        root = Path(guard.__file__).parent / "web"
        self.assertIn('href="#ai"', (root / "index.html").read_text())
        js = (root / "app.js").read_text()
        study = js.split("function aiLayers(){", 1)[1].split("function companies(", 1)[0]
        self.assertIn("page==='ai')aiLayers()", js)
        self.assertIn("caseList(names,studies.layers)", study)
        self.assertIn("else caseList(names,null,cubaCount)", js)
        self.assertIn("const names=Object.keys(book).filter(inAI)",study)
        self.assertIn("names.filter(cubaMember).length",js)
        self.assertIn("const cubaMember=t=>profile(t)?.layer==='Cuba'&&!inAI(t)",js)
        self.assertIn("if(cubaCount&&q==='cuba')return cubaMember(t)",js)
        self.assertIn("const cubaHash='#companies?theme=Cuba'",js)
        self.assertIn("updateDirectory=null",js)
        self.assertNotIn('href="#cuba"',(root/"index.html").read_text().lower())
        self.assertEqual(js.count("box('case-id'"),1)
        self.assertIn("study.stage!=='reviewed'",js)
        self.assertIn("panel.resetAt===data.resetAt",js)
        self.assertIn("sourceList(row.sources)", js)
        self.assertIn("button.dataset.layer", js)
        for forbidden in ("stockCalls", "ratingBadge(", "innerHTML", "fetch(", "aiResearch"):
            self.assertNotIn(forbidden, study)

    def test_statement_fallback_for_unbound_previews_and_date_mismatch(self):
        js=(Path(guard.__file__).parent/"web/app.js").read_text()
        helper=js[js.index("  function statements("):js.index("  function appendStatements(")]
        subprocess.run(["node","-e",helper+"""
            const assert=require("node:assert/strict");
            const studyFor=()=>null, data={};
            let publicationIndex=null,desk=null;
            assert.equal(statements("ABC"),null);
            publicationIndex={financialMetrics:{ABC:{cik:5}}};
            assert.equal(statements("ABC"),null);
            data.asOf="2026-12-10T18:00:00Z";
            publicationIndex.asOf="2026-12-09T18:00:00Z";
            assert.equal(statements("ABC"),null);
            publicationIndex.asOf=data.asOf;
            assert.deepEqual(statements("ABC"),{cik:5});
            assert.equal(statements("OTHER"),null);
        """],check=True)

    def test_sensitive_content(self):
        values = [
            "user" + "@" + "domain.invalid", "user" + "%2540" + "domain.invalid",
            "/" + "Users" + "/example/foo", "file" + "://" + "/store",
            "gh" + "p_" + "A" * 32, "P" + "K" + "Z" * 18,
            "sk" + "-proj-" + "x" * 50, "github" + "_pat_" + "Z" * 40,
            "AK" + "IA" + "Z" * 16, "Bearer" + " " + "Z" * 32,
            "-----BEGIN " + "PRIVATE KEY-----", "X-Scout-" + "Token",
            "secret" + ": " + "test", "APCA_API_KEY_ID" + "=" + "test",
            "ey" + "J" + "Z" * 10 + "." + "Z" * 20 + "." + "Z" * 10,
            "ab" + chr(0x202E) + "cd", chr(0), "C" + "ODEX_HOME",
            "http" + "://host.invalid", "https" + "://127." + "0.0.1",
            "https" + "://unapproved.invalid", "https" + "://www.sec.gov.elsewhere.invalid",
            "https" + "://hidden" + "@" + "www.sec.gov", "https://www.sec.gov/?key" + "=opaque",
            "https://www.sec.gov/?" + "X-Amz-" + "Signature" + "=private",
            "https://www.sec.gov/a" + "?" + "tracking" + "=something",
            "https://www.sec.gov/a" + "%3F" + "sid" + "%3D" + "test",
            "https://www.sec.gov/" + "aB9" * 16,
        ]
        for idx, value in enumerate(values):
            with self.subTest(case=idx), self.assertRaises(guard.Blocked):
                guard.inspect("data.json", json.dumps({"title": value}).encode())
        escaped = '{"x":"user' + '\\u0040' + 'domain.invalid"}'
        with self.assertRaises(guard.Blocked):
            guard.inspect("data.json", escaped.encode())

    def test_public_sources(self):
        guard.inspect("data.json", json.dumps(dict(
            date="2026-12-22", price=0.97, neutral=None,
            url="https://www.sec.gov/Archives/edgar/data/00/000011222222233333/ex03.htm",
            link="https://news.google.com/rss/articles/" + "aB9" * 100,
            release="https://presscenter.iascorp.com/press-releases/news-details/2026/Innovative-Aerosystems-Reports-Fourth-Quarter-and-Full-Year-Fiscal-2026-Results/default.aspx",
            flow="Q4 operating cash +10%. Compare margin and backlog.",
        )).encode())
        guard.inspect(".github/workflows/daily.yml", b"token" + b": ${{ github.token }}")
        guard.inspect(".github/workflows/daily.yml", b"permissions:\n  id-token" + b": write\n")
        guard.inspect(".github/workflows/daily.yml", b"permissions: {pages: write, id-token" + b": write}")
        guard.inspect(".github/workflows/daily.yml", b"  - uses: actions/checkout@" + b"a" * 40)
        for name in ("guard.py", "test_guard.py"):
            guard.inspect(name, (Path(guard.__file__) if name=="guard.py" else Path(__file__)).read_bytes())

    def test_binary_invalid_and_duplicates(self):
        for body in (b"", b"{{", b'{"x":1,"x":2}', b"[]\x00", b"[NaN]", bytes([255])):
            with self.assertRaises(guard.Blocked):
                guard.inspect("data.json", body)

    def test_misdirected_static_links(self):
        for name in ("index.html", "styles.css", "web/app.js"):
            for prefix in ("https" + ":", ""):
                with self.assertRaises(guard.Blocked):
                    guard.inspect(name, (prefix + "//elsewhere.invalid/path").encode())

    def test_production_sources_reject_fixture_hosts_and_escaped_credentials(self):
        fixture = b"https" + b"://example.org/article"
        guard.inspect("test_monitor.py", fixture)
        for name in ("monitor.py", "README.md", ".github/workflows/daily.yml"):
            for raw in (fixture, b"info" + b"\\x40" + b"example.org", b"api" + b"Secret" + b"=value"):
                with self.assertRaises(guard.Blocked):
                    guard.inspect(name, raw)

    def test_cli_redacts_offending_data(self):
        marker = "never_echo_this_name"
        (self.site / marker).write_text("hidden")
        proc = subprocess.run([sys.executable, "-B", guard.__file__, "site", str(self.site)],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn(marker, proc.stdout + proc.stderr)
        self.assertNotIn(str(self.root), proc.stdout + proc.stderr)
        self.assertIn("Publication stopped", proc.stderr)


if __name__ == "__main__":
    unittest.main()
