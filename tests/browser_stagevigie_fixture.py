"""Development-only mock HTTP server. No source requests or Discord traffic."""
from src import stagevigie
RSS=b"""<rss version="2.0"><channel><title>Fixture</title><link>https://careers.fixture-company.fr/</link><description>Fixture</description><item><title>Stage Python &lt;script&gt;bad()&lt;/script&gt;</title><link>/job/1</link></item><item><title>Stage Senior</title><link>/job/2</link></item></channel></rss>"""
HTML=b'<html><a href="/category">Stage Navigation</a><a class="job" href="/job/3">Alternance data</a></html>'
def main():
    stagevigie.public_read = lambda url: (HTML if url.endswith("/html") else RSS, url, "utf-8")
    with stagevigie.make_server(8767) as server:
        print(server.origin, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
