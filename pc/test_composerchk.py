"""작업대 Composer 점검(composerchk) 시험 — 문서의 JSON 모양 · 가짜 composer 로. python -m unittest test_composerchk"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import composerchk as cc  # noqa: E402

AUDIT = {"advisories": {
    "guzzlehttp/psr7": [{"advisoryId": "PKSA-1", "packageName": "guzzlehttp/psr7", "affectedVersions": ">=2,<2.4.5",
                         "title": "Improper header validation", "cve": "CVE-2023-29197", "link": "https://github.com/advisories/x",
                         "reportedAt": "2023-04-17T16:00:00+00:00", "sources": [], "severity": "medium"}],
    "symfony/http-kernel": {"0": {"advisoryId": "PKSA-2", "packageName": "symfony/http-kernel", "affectedVersions": "<5.4.20",
                                  "title": "Cookie leak", "cve": "", "link": "", "reportedAt": "2023-02-01", "severity": "high"}}},
    "abandoned": {"swiftmailer/swiftmailer": "symfony/mailer", "old/pkg": None}}
OUTDATED = {"installed": [
    {"name": "monolog/monolog", "direct-dependency": True, "version": "2.8.0", "latest": "2.10.0", "latest-status": "semver-safe-update", "description": "Logs"},
    {"name": "guzzlehttp/guzzle", "direct-dependency": True, "version": "6.5.8", "latest": "7.9.2", "latest-status": "update-possible", "description": "HTTP"},
    {"name": "vlucas/phpdotenv", "direct-dependency": True, "version": "v5.6.1", "latest": "v5.6.1", "latest-status": "up-to-date"}]}

FAKE = r'''
import json, sys
a = sys.argv[1:]
if a[0] == "audit":
    print("Warning: something on stderr-ish line")
    print(json.dumps(%s))
    sys.exit(1)                     # 취약점이 있으면 composer 는 0 이 아닌 값으로 끝난다
if a[0] == "outdated":
    open("args.txt", "w").write(" ".join(a))
    print(json.dumps(%s))
'''


class ComposerTest(unittest.TestCase):
    def test_parse_audit(self):
        r = cc.parse_audit("PHP Warning: x\n" + json.dumps(AUDIT))
        self.assertEqual([a["package"] for a in r["advisories"]], ["symfony/http-kernel", "guzzlehttp/psr7"])   # 심각한 것부터
        self.assertEqual(r["advisories"][1]["cve"], "CVE-2023-29197")
        self.assertEqual(r["advisories"][1]["reported"], "2023-04-17")
        self.assertEqual(r["abandoned"], [{"package": "swiftmailer/swiftmailer", "replacement": "symfony/mailer"}, {"package": "old/pkg", "replacement": ""}])
        self.assertEqual(cc.parse_audit('{"advisories": []}'), {"advisories": [], "abandoned": []})
        self.assertIsNone(cc.parse_audit("No packages"))

    def test_parse_outdated_and_cmd(self):
        o = cc.parse_outdated(json.dumps(OUTDATED))
        self.assertEqual([p["name"] for p in o], ["monolog/monolog", "guzzlehttp/guzzle"])   # 최신은 빼고, 바로 올릴 수 있는 것부터
        self.assertEqual(cc.upgrade_cmd("composer", "monolog/monolog", "2.10.0", True), "composer update monolog/monolog --with-dependencies")
        self.assertEqual(cc.upgrade_cmd("php composer.phar", "guzzlehttp/guzzle", "7.9.2", False), "php composer.phar require guzzlehttp/guzzle:^7.9 --with-all-dependencies")
        with self.assertRaises(ValueError):
            cc.upgrade_cmd("composer", "a/b; rm -rf /", "1.0", True)

    def test_check_with_fake_composer(self):
        tmp = tempfile.mkdtemp(prefix="cc-")
        old = cc.find
        try:
            with self.assertRaises(ValueError):
                cc.check(tmp)                                     # composer.json 없음
            for n in ("composer.json", "composer.lock"):
                with open(os.path.join(tmp, n), "w") as f:
                    f.write("{}")
            fake = os.path.join(tmp, "fake.py")
            with open(fake, "w", encoding="utf-8") as f:
                f.write(FAKE % (repr(AUDIT), repr(OUTDATED)))
            cc.find = lambda root: ([sys.executable, fake], "composer")
            r = cc.check(tmp)
            self.assertEqual(r["errors"], [])
            self.assertEqual(len(r["advisories"]), 2)
            self.assertEqual(r["outdated"][1]["cmd"], "composer require guzzlehttp/guzzle:^7.9 --with-all-dependencies")
            with open(os.path.join(tmp, "args.txt")) as f:
                self.assertIn("--locked", f.read())               # vendor 가 없으면 lock 파일 기준
            os.remove(os.path.join(tmp, "composer.lock"))
            r = cc.check(tmp)
            self.assertIn("composer.lock", r["errors"][0])
            cc.find = lambda root: (None, "composer 를 찾지 못했습니다")
            with self.assertRaises(ValueError):
                cc.check(tmp)
        finally:
            cc.find = old
            shutil.rmtree(tmp, ignore_errors=True)

    def test_say(self):
        """진짜 composer 2 의 오류 글(칸에 맞춰 잘린 줄 · 사용법) → 한 줄."""
        raw = ("  The openssl extension is required for SSL/TLS protection but is not available. If you can not enable the openssl ex  \r\n"
               "  tension, you can disable this error  \r\n\r\naudit [--no-dev] [-f|--format FORMAT]")
        self.assertIn("extension=openssl", cc.say(raw))
        self.assertEqual(cc.say("  Some pack  \n  age failed  \n\nshow [--all] [--locked]"), "Some package failed")
        self.assertEqual(cc.say(""), "출력 없음")


if __name__ == "__main__":
    unittest.main()
