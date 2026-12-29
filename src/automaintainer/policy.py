"""Trusted local policy. No provider output participates in permission checks."""

import hashlib
import os
import re
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal

import yaml
from pydantic import ConfigDict, Field

from .domain import Model


class Security(Model):
    forbidden_paths: list[str] = []
    require_approval: list[str] = []


class Policy(Model):
    model_config = ConfigDict(strict=True)
    version: int = Field(ge=1, le=1)
    autonomy_level: int = Field(ge=0, le=2)
    dry_run: bool = True
    security: Security = Security()


class Decision(Model):
    status: Literal["REJECTED", "WAITING_FOR_APPROVAL", "APPROVED"]
    reason: str
    publication_allowed: Literal[False] = False


def load_policy(root: Path) -> Policy:
    path = root / ".automaintainer.yml"
    pin = os.getenv("AM_POLICY_SHA256")
    ceiling = int(os.getenv("AM_MAX_LEVEL", "2"))
    if not 0 <= ceiling <= 2:
        raise ValueError("Invalid global level")
    if path.is_symlink():
        raise ValueError("Linked policy")
    try:
        info = path.stat()
    except FileNotFoundError:
        if pin is not None:
            raise ValueError("Missing pinned policy") from None
        return Policy(version=1, autonomy_level=ceiling)
    if not path.is_file() or info.st_nlink != 1 or info.st_size > 16384 or not pin:
        raise ValueError("Untrusted policy")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin.lower():
        raise ValueError("Policy mismatch")
    try:
        for token in yaml.scan(raw):
            if isinstance(
                token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken)
            ):
                raise ValueError("Unsupported YAML")

        def unique(node: yaml.Node) -> None:
            if isinstance(node, yaml.MappingNode):
                keys = set()
                for key, value in node.value:
                    if (
                        not isinstance(key, yaml.ScalarNode)
                        or key.value in keys
                        or key.value == "<<"
                    ):
                        raise ValueError("Duplicate or invalid key")
                    keys.add(key.value)
                    unique(value)

        document = yaml.compose(raw, Loader=yaml.SafeLoader)
        if document is None:
            raise ValueError("Empty policy")
        unique(document)
        policy = Policy.model_validate(yaml.safe_load(raw))
    except (yaml.YAMLError, RecursionError) as error:
        raise ValueError("Invalid policy") from error
    if not policy.dry_run:
        raise ValueError("Publication disabled")
    for pattern in policy.security.forbidden_paths + policy.security.require_approval:
        if (
            not pattern.strip()
            or "\\" in pattern
            or pattern.startswith("/")
            or ".." in pattern.split("/")
        ):
            raise ValueError("Invalid path pattern")
    policy.autonomy_level = min(policy.autonomy_level, ceiling)
    return policy


def matches(path: str, patterns: list[str]) -> bool:
    return any(
        fnmatchcase(path, p.lower()) or (p.startswith("**/") and fnmatchcase(path, p[3:].lower()))
        for p in patterns
    )


def security_review(policy: Policy, path: str, text: str = "") -> Decision:
    name = path.lower()
    parts = name.split("/")
    if (
        any(
            p in {"", ".", "..", ".git", ".automaintainer.yml", ".env"}
            or p.startswith(".env.")
            or p.endswith((".key", ".pem"))
            for p in parts
        )
        or "\\" in name
        or ":" in name
        or matches(name, policy.security.forbidden_paths)
    ):
        return Decision(status="REJECTED", reason="Forbidden path")
    if re.search(
        r"BEGIN .*PRIVATE KEY|(?:password|api[_-]?key|secret|token)\s*[:=]\s*['\x22]\S+", text, re.I
    ):
        return Decision(status="REJECTED", reason="Possible secret")
    if re.search(
        r"(^|/)(auth|migrations|infrastructure|\.github/workflows)([./_-]|$)", name
    ) or matches(name, policy.security.require_approval):
        return Decision(status="WAITING_FOR_APPROVAL", reason="Sensitive path")
    return Decision(status="APPROVED", reason="Local path checks passed")
