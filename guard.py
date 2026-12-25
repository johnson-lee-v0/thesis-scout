"""Pre-publication boundary. Scans a standalone checkout or a Pages artifact.

Use python3 -B guard.py source PATH before committing and
python3 -B guard.py site PATH immediately before artifact upload.
Only constant diagnostics are emitted. Never print suspect bytes or paths.
"""
import argparse
import html
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

WEB = {"index.html", "styles.css", "app.js"}
SITE = WEB | {"data.json"}
SOURCE = {"web/" + name for name in WEB} | {
    "indexscan.py", "test_indexscan.py", "sp500.json", "models.json", "impacts.json", "test_decisions.py",
    "research.json", "earlier.json", "variants.json", "alpaca_feed.py", "personal.py", "test_alpaca_feed.py",
    "theses.json", "studies.json", "briefs.json", "forecasts.json", "outlook.py", "test_outlook.py",
    "watch.json", "cases.json", "checks.json", "dispersion.py", "test_dispersion.py", "market.py", "test_market.py", "assumptions.json", "themes.json",
    "fundamentals.json", "valuation.py", "test_valuation.py",
    "reviews.json", "monitor.py", "publish.py", "guard.py", "test_publish.py",
    "test_monitor.py", "test_guard.py", ".github/workflows/daily.yml",
    "README.md", ".gitignore",
}
SOURCE |= {"twrating.py", "twreviews.json", "taiwan.py", "taiwan50.json", "test_taiwan.py", "closing.py", "closing.json", "ratios.json", "recheck.py", "independent.py", "indexqueries.json", "desk.py", "test_desk.py", "outlooks.json"} | {f"coverage-{i}.json" for i in range(10)}
SOURCE |= {"scout.py", "evidence.py", "test_loop.py", "prompts.json", "snapshot.json", "reports.json", "review_log.json"}
LIMIT = 8 * 1024 * 1024


# A blocked input might itself contain credentials, including in its name.
class Blocked(ValueError):
    """Only constructed with fixed, nonsensitive categories."""


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


# Provider-specific prefixes and ordinary unlabelled credential formats.
PROVIDER_PATTERN = re.compile(r"""
    (?<![\w])(?:
        gh[pousr]_[a-zA-Z0-9]{15,}|github_pat_[\w]{20,}|
        (?:AKIA|ASIA|AIDA)[A-Z0-9]{16}|(?:PK|AK)[A-Z0-9]{18}|
        AIza[\w-]{30,}|ya29\.[\w-]{20,}|xox[baprs]-[\w-]{12,}|
        glpat-[\w-]{15,}|(?:sk|rk|pk)_(?:live|test)_[\w]{8,}|
        sk-[\w-]{14,}|eyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}
    )|
    (?i:-----BEGIN\s+(?:[A-Z0-9 ]{1,48}\s+)?PRIVATE\s+KEY|ssh-(?:rsa|ed25519)\s+[\w+/=]{16,}|
        \b(?:Bearer|Basic)\s+[A-Za-z0-9_./+=~-]{8,}|
        (?:postgres(?:ql)?|mysql|rediss?|mongodb(?:\+srv)?|ftp|file|ssh)://|
        \b(?:x-(?:amz-(?:credential|security-token|signature)|goog-signature))\b)
    """, re.X)
SENSITIVE = re.compile(r"""(?ix)
    (?<![A-Za-z0-9])(?:[a-z0-9]+[-_ ]{1,2}){0,3}
    (?:(?:api|client|access|refresh|github|alpaca|openai|oauth)(?:key|secret|token)|
    api[-_ ]?key(?:[-_ ]?id)?|access[-_ ]?key(?:[-_ ]?id)?|client[-_ ]?id|
    private[-_ ]?key|token|secret(?:[-_ ]?key)?|pass(?:word|phrase|wd)|pwd|
    auth(?:orization)?|cookie|credential[s]?|session[-_]?(?:id|key)|
    apca[-_]api[-_]key[-_]id|account[-_ ]?(?:number|id)|brokerage[-_ ]?id)
    ['"]?\s*[:=]\s*["']?[^\s,'"\]}]{1,}
    |[?&](?:key|code|sig|access|sid|signature|policy|jwt|auth|expires|sso|sas|credential|token)=
    """)
PRIVATE = re.compile(r"""(?ix)
    [a-z0-9._%+\-]{1,128}@[a-z0-9.\-]{1,200}\.[a-z]{2,24}\b
    |(?:^|[\s"'(=:/])(?:~[/\\]|[/\\](?:users|home|private|var/folders|tmp|mnt/data|root|volumes)[/\\])
    |(?:local-data|\.ssh|\.aws|\.config/gh|\.codex)[/\\]
    |\b(?:local[Hh]ost|127\.0\.0\.1|0\.0\.0\.0|169\.254\.169\.254)\b
    |(?<!\w)(?:X-Scout[-]Token|running\.url|scout[_]session|CODEX[_]HOME)\b
    |(?:\+?1[ -.])?\([2-9]\d\d\)[ -.]*\d{3}[ -.]\d{4}\b
    |\b[2-9]\d\d[- ][2-9]\d\d[- ]\d{4}\b
    |\b(?:my|your|personal)\s+(?:cash balance|home address|portfolio value|bank account|account number)\b
    |\$\{\{\s*secrets[.\[]
    """)
URL = re.compile(r"""(?i)\b(?:https?|file|ftp|ssh|data|javascript):(?:/{2}|[^\s"'{}<>])[^\s"'<>\x60]*""")
ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))")
OPAQUE = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/_=-]{32,}(?![A-Za-z0-9+/])")
WORD = r"(?:[0-9]{4}Q[1-4]|B2B|[A-Za-z]{1,20}|\d{1,8}|[A-Za-z]{1,3}\d{1,4}|\d{1,4}[A-Za-z]{1,3})"
HEADLINE = re.compile(rf"(?<=/)(?:{WORD}[-_]){{3,}}{WORD}(?=[/.]|$)")
# A feed article ID is an opaque public identifier, only on Google's RSS path.
NEWS_ID = re.compile(r"https[:]//news\.google\.com/rss/articles/[A-Za-z0-9_=-]+")
PIN = re.compile(r"(?m)^\s*-?\s*uses:\s*actions/[\w.-]+@[a-fA-F0-9]{40}\b")

def issuer_notice(raw):
    return bool(re.fullmatch(
        r"https[:]//mopsov[.]twse[.]com[.]tw/mops/web/ajax_t05sr01_1[?]firstin=true&stp=1&step=1&SEQ_NO=[0-9]{1,3}&SPOKE_TIME=[0-9]{6}&SPOKE_DATE=20[0-9]{6}&COMPANY_ID=[0-9]{4}", raw))


def _urls(text, data, test=False):
    if data:
        require(not re.search(r"(?<!:)//[a-z0-9.-]+\.[a-z]{2,}", text, re.I),
                "protocol-relative URL")
    for match in URL.finditer(text):
        raw = match[0].rstrip("),.;:]")
        if not data and not raw.lower().startswith(("http:", "https:")):
            continue
        # Code can use string templates for fixed feed URLs. Only complete links
        # are accepted in JSON, where the builder also enforces per-feed paths.
        if not data and raw.lower().rstrip("/") in ("https:", "http:"):
            continue
        if not data and raw.startswith(("http://www.w3.org/", "http://purl.org/")):
            continue
        url = urlsplit(raw)
        host = url.hostname or ""
        require(url.scheme == "https" and url.username is None and url.password is None
                and "\\" not in raw and ("." in host or not data) and url.port is None,
                "unsafe address")
        require(not host.endswith((".internal", ".local", ".local" + "host", ".lan")),
                "private address")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise Blocked("numeric address")
        fixture = test and (host in {"example.com", "example.org"} or host.endswith((".invalid", ".example")))
        require(host in HOSTS or fixture, "unapproved source")
        if data:
            require(not url.query or issuer_notice(raw), "unapproved source")
            require(url.netloc == host and not url.path.startswith("//"), "ambiguous URL")


# Approved, exact public hosts. The publisher validates specific feeds and URLs.
HOSTS = frozenset("""
    www2.paloaltonetworks.com ir.qnityelectronics.com www.merck.com
    mopsov.twse.com.tw www.paloaltonetworks.com www.deltaww.com www.transdigm.com
    www.liteon.com www.bizlinktech.com press.asus.com www.foxconn.com www.wistron.com www.accton.com
    corporate.fetnet.net www.wiwynn.com www.winbond.com www.emctw.com
    chartexchange.com investors.fico.com ir.asteralabs.com ir.expediagroup.com ir.medline.com
    newsroom.paypal-corp.com newsroom.servicenow.com quickbooks.intuit.com vantagescore.com
    www.bookingholdings.com www.cmcsa.com www.ferrovial.com www.fhfa.gov www.hud.gov www.proshares.com
    am.landg.com announcements.asx.com.au corporate.ovhcloud.com group.ntt investor.rambus.com
    investors.cargurus.com investors.cecoenviro.com investors.unity.com ir.clearme.com ir.mi.com
    ir.scripps.com kind.krx.co.kr oag.ca.gov plc.autotrader.co.uk privatebank.barclays.com
    privatebank.jpmorgan.com privatewealth.brookfield.com research-center.amundi.com russellinvestments.com www.aberdeeninvestments.com
    www.alliancebernstein.com www.allianzgi.com www.allspringglobal.com www.apollo.com www.assetmanagement.hsbc.co.uk
    www.avivainvestors.com www.bnpparibas-am.com www.bny.com www.capitalgroup.com www.carmignac.com
    www.columbiathreadneedle.com www.franklintempleton.com www.generali-investments.com www.hemnetgroup.se www.im.natixis.com
    www.invesco.com www.janushenderson.com www.juliusbaer.com www.kkr.com www.lazardassetmanagement.com
    www.lmoc.com.tw www.lombardodier.com www.macquarie.com www.mandg.com www.mfs.com
    www.nb.com www.partnersgroup.com www.pgim.com www.phison.com www.pimco.com
    www.principalam.com www.proximus.com www.rbcwealthmanagement.com www.robeco.com www.sakura.ad.jp
    www.schroders.com www.schwab.com www.scout24.com www.troweprice.com www.vontobel.com
    www.waystar.com www.wellington.com www.wellsfargoadvisors.com www.yuden.co.jp www1.hkexnews.hk
    wwwfile.realtek.com
    investors.cvshealth.com investors.on-running.com ir.deckers.com s206.q4cdn.com www.cvshealth.com
    am.gs.com am.jpmorgan.com assets.realclear.com corporate.vanguard.com investor.hp.com
    investors.onespan.com investors.yext.com ir.manutd.com nicholasmugalli.substack.com pbs.twimg.com
    s27.q4cdn.com sbgi.net www.binance.com www.blackrock.com www.citriniresearch.com
    www.goldmansachs.com www.intel.com www.mediatek.com www.ubs.com
    www.spglobal.com www.ishares.com www.nasdaqtrader.com api.nasdaq.com www.nasdaq.com indexes.nasdaq.com www.nyse.com investors.intuit.com singlefamily.fanniemae.com filecache.investorroom.com mda-en.investorroom.com
    situational-awareness.ai www.berkshirehathaway.com ai-2027.com www.oaktreecapital.com finance.yahoo.com investor.vistracorp.com
    alpaca.markets api.alpaca.markets assets-ir.tesla.com cirpapple.substack.com data.alpaca.markets docs.alpaca.markets
    investor.analog.com investor.asml.com investor.cadence.com investor.okta.com investor.ti.com investors.arm.com
    ir.emerson.com ir.ondas.com ir.zscaler.com learn.microsoft.com mda.space media.monolithicpower.com
    news.skhynix.com news.synopsys.com newsroom.arm.com newsroom.lufthansagroup.com ourbrand.asml.com paper-api.alpaca.markets
    pr.tsmc.com s202.q4cdn.com s22.q4cdn.com s25.q4cdn.com www.apple.com www.bmwgroup.com
    www.cloudflare.com www.deere.com www.emerson.com www.garmin.com www.netskope.com www.researchgate.net
    www.tsmc.com www.viasat.com
    www.fda.gov www.moomoo.com blogs.nvidia.com www.ssga.com www.vaneck.com www.globalxetfs.com procureetfs.com www.rexshares.com
    www.novonordisk-us.com files.kff.org www.aboutamazon.com cloud.google.com spratings.spglobal.com
    www.uber.com zagdaily.com www.london.gov.uk yougov.com www.standard.co.uk www.reddit.com www.lyft.com waymo.com
    morfit.com investor.hasbro.com investor.salesforce.com
    huggingface.co openapi.twse.com.tw www.tsx.com money.tmx.com www.globenewswire.com www.oracle.com www.marketwatch.com
    abc.xyz assets.claude.com bgandg.com corp.hasbro.com corporate.lowes.com funko.com greenstocknews.com
    investor.anthropic.com investor.atmeta.com investor.avinc.com investor.bloomenergy.com investor.cognex.com
    investor.factset.com investor.funko.com investor.iridium.com investor.lilly.com investor.nvidia.com investor.oracle.com
    investor.sandisk.com investor.uber.com investors.agilityrobotics.com investors.cognizant.com investors.constellationenergy.com
    investors.coreweave.com investors.gxo.com investors.hpe.com investors.micron.com investors.nielseniq.com investors.nxp.com
    investors.quantaservices.com investors.rocketlabcorp.com investors.teradyne.com investors.transunion.com investors.vertiv.com
    ir.applieddigital.com ir.appliedmaterials.com ir.kla.com ir.kratosdefense.com ir.macom.com ir.netease.com ir.procept-biorobotics.com
    ir.redcatholdings.com ir.similarweb.com ir.symbotic.com ir.theice.com isrg.intuitive.com magic.wizards.com news.medtronic.com
    newsroom.ibm.com newsroom.transunion.com nvidianews.nvidia.com rocketlabcorp.com rss.globenewswire.com statementdog.com stockhouse.com
    symbotic.gcs-web.com techcrunch.com www.apotex.com www.businesswire.com www.cms.gov www.evaluta.dk www.ftc.gov www.gevernova.com
    www.hiwin.tw www.identityvgame.com www.l3harris.com www.marvelrivals.com www.moodys.com www.pfizer.com www.prnewswire.com
    www.reuters.com www.similarweb.com www.taisounds.com www.unitedhealthgroup.com www.verisk.com www.wherewindsmeetgame.com
    corporate.celestica.com www.corning.com investor.corning.com investor.ciena.com
    investor.lumentum.com ir.coherent.com investor.marvell.com fred.stlouisfed.org
    presscenter.iascorp.com www.lemonade.com investor.xpel.com earningscalls.dev www.investing.com www.stockwatch.com
    www.ecb.europa.eu www.bls.gov www.bankofengland.co.uk www.boj.or.jp
    www.ferc.gov www.ercot.com clerk.house.gov www.gov.uk iren.gcs-web.com
    www.sivers-semiconductors.com newsroom.st.com www.digipowerx.com investors.terawulf.com
    www.undiscoveredcompounders.com www.undiscoveredresources.com
    www.sec.gov data.sec.gov www.federalreserve.gov news.google.com
    www.atlassalt.com vulcanminerals.ca cabralgold.com radissonmining.com
    www.newsfilecorp.com feeds.newsfilecorp.com
    nebius.com www.cfbenchmarks.com www.strategy.com
    english.taiwanmobile.com www.advantech.com www.chromaate.com www.cht.com.tw www.cna.com.tw
    www.ctbcholding.com www.firstholding.com.tw www.fubon.com www.gce.com.tw www.hnfhc.com.tw
    www.megaholdings.com.tw www.nanya.com www.npc.com.tw www.sinopac.com www.tcfhc.com.tw
    www.tsholdings.com.tw www.twse.com.tw www.yuantaetfs.com www.zdtco.com wwwc.twse.com.tw
    www.esunbank.com
    tantalus.com stockanalysis.com www.bankofcanada.ca github.com
    johnson-lee-v0.github.io x.com www.sotwe.com teapaw.org
""".split())


def _content(raw, data, static=False, test=False):
    # Re-check escaping layers, including HTML, JSON, percent and JS escapes.
    # Unbounded nesting, invisible overrides, binary payloads and unknown codecs fail.
    text = unicodedata.normalize("NFKC", raw)
    for _ in range(5):
        require(not any(unicodedata.category(c) in ("Cc","Cf","Cs") and c not in "\t\r\n"
                        for c in text), "invalid character")
        require(not PROVIDER_PATTERN.search(text), "credential pattern")
        require(not SENSITIVE.search(text), "sensitive parameter")
        require(not PRIVATE.search(text), "private information")
        _urls(text, data or static, test)
        cleaned = NEWS_ID.sub("", PIN.sub("", text))
        # Split readable press-release slugs without exempting whole URLs.
        cleaned = URL.sub(lambda m: HEADLINE.sub(" ", m[0]).replace("/", " "), cleaned)
        for value in OPAQUE.findall(cleaned):
            if re.fullmatch(r"\d+", value):
                continue
            mixed = sum(bool(re.search(p, value)) for p in ("[A-Z]", "[a-z]", "[0-9]"))
            require(not (mixed == 3 or re.fullmatch(r"[a-fA-F0-9]{32,}", value)
                         or (mixed == 2 and len(value) > 50 and "-" not in value)),
                    "opaque text")
        reduced = html.unescape(unquote(text, errors="strict")).replace("\\/", "/")
        def decoded(match):
            c = chr(int(match[1] or match[2], 16))
            # Source code needs regexes for filtering controls from feeds.
            return c if data or static or c.isprintable() else match[0]
        reduced = ESCAPE.sub(decoded, reduced)
        if reduced == text:
            return
        text = unicodedata.normalize("NFKC", reduced)
    raise Blocked("nested encoding")


def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def inspect(name, body):
    """Scan a public payload. Do not report raw exceptions from parsers."""
    require(name in SOURCE | SITE, "unapproved path")
    require(0 < len(body) <= LIMIT, "invalid size")
    try:
        text = body.decode("utf-8")
        data = name.endswith(".json")
        if name == "personal.py":
            # Only the local read-only viewer may declare this exact loopback bind.
            text = re.sub(r'(?m)^ADDRESS = "127[.]0[.]0[.]1"$', "", text)
        if name == ".github/workflows/daily.yml":
            text = re.sub(r"(?m)^ *persist-credentials[:] *false *$", "", text)
            text = re.sub(r"(?m)^([ ]*[a-z-]*token): *\$\{\{ *github\.token *\}\} *$", r"\1", text)
            text = re.sub(r"(?m)(^ *|[{,] *)id-token[:] *write(?= *(?:$|[,}#]))", r"\1", text)
        _content(text, data, name.removeprefix("web/") in WEB, name.startswith("test_"))
        if data:
            obj = json.loads(text, object_pairs_hook=_pairs)
            require(isinstance(obj, (list, dict)), "invalid document")
            # Scan canonical decoded values, even when a source used escapes.
            _content(json.dumps(obj, ensure_ascii=False, allow_nan=False), True)
    except Blocked:
        raise
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        raise Blocked("malformed content") from None


def scan(root, mode):
    """Read only manifest entries. A site must be complete before deployment."""
    require(mode in ("source", "site"), "unknown mode")
    allowed = SOURCE if mode == "source" else SITE
    seen = set()
    def visit(base, prefix=""):
        with os.scandir(base) as entries:
            for entry in entries:
                path = prefix + entry.name
                require(not entry.is_symlink(), "symbolic link")
                if mode == "source" and path == ".git" and entry.is_dir(follow_symlinks=False):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    require(any(n.startswith(path + "/") for n in allowed), "unexpected directory")
                    visit(entry.path, path + "/")
                    continue
                require(path in allowed and entry.is_file(follow_symlinks=False), "unexpected file")
                fd = os.open(entry.path, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    st = os.fstat(fd)
                    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "unsafe file type")
                    try:
                        body = stream.read(LIMIT+1)
                        inspect(path, body)
                        if mode == "site":
                            if path == "data.json":
                                require(b"personalAsOf" not in body and b"discoveryPrices" not in body, "personal edition")
                            require(b"moomoo" not in body.lower() and b"privateConsensus" not in body,
                                    "unsupported public comparison")
                    except Blocked as exc:
                        raise Blocked(path + " (" + str(exc) + ")") from None
                    seen.add(path)
    try:
        root = Path(root)
        require(not root.is_symlink() and root.is_dir(), "invalid root")
        visit(root)
        require(seen == allowed, "incomplete manifest")
        return len(seen)
    except OSError:
        raise Blocked("unreadable input") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("source", "site"))
    parser.add_argument("path", type=Path)
    options = parser.parse_args()
    try:
        count = scan(options.path, options.mode)
    except Blocked as exc:
        print("Publication stopped:", exc, file=sys.stderr)
        raise SystemExit(1)
    print("Checked", count, "allowlisted files.")
