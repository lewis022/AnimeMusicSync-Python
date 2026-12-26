# Adapted from publish/anime-music-sync/scripts/core.py
# Copyright (c) 2026 AnimeMusicSync contributors. MIT, see LICENSE.
import unicodedata


def norm(t):
    return "".join(
        c for c in unicodedata.normalize("NFKC", t).casefold() if c.isalnum()
    )
