import hashlib


def content_hash(company: str, title: str, description: str) -> str:
    raw = f"{company.lower().strip()}|{title.lower().strip()}|{description.strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def is_duplicate(existing_hashes: set, job_hash: str) -> bool:
    return job_hash in existing_hashes
