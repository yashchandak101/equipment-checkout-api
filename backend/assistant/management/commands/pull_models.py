"""Downloads the models from the settings, if they run in an Ollama of our own.

    LLM_URL=http://localhost:11434/v1 LLM_MODEL=qwen3.5:4b python manage.py pull_models

A model that's already there takes a second. Services such as OpenAI have their models already, so
there's nothing to do for them.
"""

import json
from typing import Any

import urllib3
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

# A download can take long. But if nothing at all arrives for two minutes, it's stuck.
TIMEOUT = urllib3.Timeout(connect=5, read=120)


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args: Any, **options: Any) -> None:
        wanted = [
            (settings.EMBEDDINGS_URL, settings.EMBEDDINGS_MODEL),
            (settings.LLM_URL, settings.LLM_MODEL),
        ]
        http = urllib3.PoolManager()
        for address, model in wanted:
            if address and model:
                self.pull(http, address.removesuffix("/v1"), model)

    def pull(self, http: urllib3.PoolManager, server: str, model: str) -> None:
        try:
            if http.request("GET", f"{server}/api/version", timeout=TIMEOUT).status != 200:
                self.stdout.write(f"{server} isn't an Ollama, so {model} has to be there already.")
                return
            self.stdout.write(f"{model} …", ending="")
            self.stdout.flush()
            answer = http.request(
                "POST",
                f"{server}/api/pull",
                json={"model": model},
                timeout=TIMEOUT,
                preload_content=False,
            )
            # It tells how far it is, one line at a time. An error comes the same way.
            last: dict[str, Any] = {}
            for line in answer:
                last = json.loads(line)
                if "error" in last:
                    break
        except (urllib3.exceptions.HTTPError, ValueError) as error:
            raise CommandError(f"{model} couldn't be downloaded: {error!r}") from error
        if last.get("status") != "success":
            raise CommandError(f"{model} couldn't be downloaded: {last.get('error', last)}")
        self.stdout.write(" is there.")
