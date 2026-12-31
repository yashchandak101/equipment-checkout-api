from prometheus_client import Counter

SEARCHES = Counter("searches_total", "Searches, by what answered them", ["by"])
