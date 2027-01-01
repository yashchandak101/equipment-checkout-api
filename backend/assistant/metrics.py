from prometheus_client import Counter, Histogram

ANSWERS = Counter("assistant_answers_total", "Questions, by how they ended", ["model", "status"])
ANSWER_SECONDS = Histogram(
    "assistant_answer_seconds",
    "Time from the question to the whole answer",
    ["model"],
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300),
)
FIRST_WORD_SECONDS = Histogram(
    "assistant_first_word_seconds",
    "Time from the question to the first words of the answer",
    ["model"],
    buckets=(0.25, 0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
TOKENS = Counter("assistant_tokens_total", "What models read and wrote", ["model", "kind"])
TOOLS_USED = Counter("assistant_tools_total", "Tools that a model used", ["tool", "outcome"])
PROPOSALS = Counter("assistant_proposals_total", "Changes it prepared, by decision", ["decision"])
