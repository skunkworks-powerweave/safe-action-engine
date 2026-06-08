"""A reusable "never-auto-act" guard for consequential state transitions.

The core invariant: a record physically cannot enter a *gated* (consequential,
hard-to-reverse) status without a human's verbatim sign-off on file. The guard
is enforced at two moments:

* at construction (``__post_init__``) — building a record directly in a gated
  status without the required, non-empty sign-off fields raises
  :class:`SignoffRequired`;
* at mutation (``__setattr__``) — assigning a record *into* a gated status, or
  clearing a required sign-off field while the record is already gated, re-runs
  the gate and **rolls the assignment back** (restoring the prior value) before
  re-raising. This closes the in-memory bypass window an attribute write would
  otherwise open.

It is domain-neutral. You declare, per record class, three things: the name of
the status field, the set of statuses that demand sign-off, and which sign-off
fields are required (default ``verbatim_response`` + ``responsible_owner``). An
optional substance floor rejects a verbatim that is present but trivially short.

Use it either by subclassing :class:`SignoffGatedRecord` or by applying the
:func:`signoff_gated` dataclass decorator.
"""
from __future__ import annotations

from typing import Iterable, Optional, Sequence, Tuple


#: Sentinel distinguishing "field was never set" from "field set to ``None``"
#: during a rollback. A bare ``object()`` is intentional — it is never equal to
#: any real value.
_UNSET: object = object()

#: Default sign-off fields a gated record must carry, both non-empty.
DEFAULT_REQUIRED_SIGNOFF_FIELDS: Tuple[str, ...] = (
    "verbatim_response",
    "responsible_owner",
)

#: Default substance floor (in non-whitespace characters) for the verbatim
#: rationale, so the recorded authorization is specific enough to be meaningful
#: when read back long after the fact. ``0`` disables the length check (presence
#: of a non-empty string is still required).
DEFAULT_VERBATIM_MIN_LENGTH: int = 50


class SignoffRequired(Exception):
    """The never-auto-act contract was violated.

    Raised when a record in a gated status is constructed — or mutated into one
    — without every required sign-off field populated with a substantive value.
    """


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


class SignoffGatedRecord:
    """Mixin that gates entry into consequential statuses behind a human sign-off.

    Subclasses configure the gate with three class attributes:

    * ``_status_field`` — the attribute name holding the record's status.
    * ``_gated_statuses`` — statuses that require sign-off (anything else is
      free to set, e.g. an advisory ``"recommended"`` row).
    * ``_required_signoff_fields`` — fields that must all be non-empty strings
      while the record is in a gated status (default
      :data:`DEFAULT_REQUIRED_SIGNOFF_FIELDS`).

    and, optionally, ``_verbatim_field`` + ``_verbatim_min_length`` to enforce a
    substance floor on the verbatim rationale.

    Subclasses that are dataclasses should call :meth:`_arm_signoff_gate` as the
    final statement of their ``__post_init__`` (or rely on the
    :func:`signoff_gated` decorator, which wires this automatically). Arming is
    deferred to the *end* of construction because a dataclass's generated
    ``__init__`` assigns fields one at a time; the gate must run once against the
    fully-populated record, never against partial intermediate state.
    """

    # ── Per-class configuration (override in subclasses) ──────────
    _status_field: str = "status"
    _gated_statuses: Tuple[str, ...] = ()
    _required_signoff_fields: Tuple[str, ...] = DEFAULT_REQUIRED_SIGNOFF_FIELDS
    _verbatim_field: Optional[str] = "verbatim_response"
    _verbatim_min_length: int = DEFAULT_VERBATIM_MIN_LENGTH

    # The set of fields whose mutation re-runs the gate: the status field plus
    # every required sign-off field. Computed lazily per instance.
    def _guarded_fields(self) -> Tuple[str, ...]:
        return (self._status_field, *self._required_signoff_fields)

    def _current_status(self) -> object:
        return getattr(self, self._status_field, None)

    def _validate_signoff_gate(self) -> None:
        """Raise :class:`SignoffRequired` if the record is gated but unsigned.

        Called from :meth:`_arm_signoff_gate` (construction) and from
        :meth:`__setattr__` whenever a guarded field is mutated.
        """
        if self._current_status() not in self._gated_statuses:
            return
        for field_name in self._required_signoff_fields:
            value = getattr(self, field_name, None)
            if not _is_nonempty_str(value):
                raise SignoffRequired(
                    f"{type(self).__name__} with {self._status_field}="
                    f"{self._current_status()!r} requires a non-empty "
                    f"{field_name!r} (human sign-off contract — never auto-act)"
                )
        # Optional substance floor on the verbatim rationale.
        if self._verbatim_field and self._verbatim_min_length > 0:
            verbatim = getattr(self, self._verbatim_field, None)
            if (
                _is_nonempty_str(verbatim)
                and len(verbatim.strip()) < self._verbatim_min_length
            ):
                raise SignoffRequired(
                    f"{type(self).__name__} with {self._status_field}="
                    f"{self._current_status()!r} requires {self._verbatim_field!r} "
                    f"of >= {self._verbatim_min_length} chars "
                    f"(got {len(verbatim.strip())}); the rationale must be "
                    "specific enough to be meaningful when read back later "
                    "(human sign-off contract)"
                )

    def _arm_signoff_gate(self) -> None:
        """Run the gate once and switch on per-attribute enforcement.

        Call this as the last line of a dataclass ``__post_init__``. It validates
        the fully-constructed record and then sets ``_gate_armed`` so subsequent
        attribute writes are gated by :meth:`__setattr__`.
        """
        self._validate_signoff_gate()
        # Bypass our own __setattr__ here: this flag is bookkeeping, not data.
        object.__setattr__(self, "_gate_armed", True)

    def __setattr__(self, name: str, value: object) -> None:
        # The gate fires only AFTER construction has armed it. During __init__
        # the dataclass sets fields one-at-a-time and the gate would fire on
        # partial state — defer until _arm_signoff_gate() runs it once with the
        # full picture.
        is_guarded_mutation = (
            name in self._guarded_fields()
            and self.__dict__.get("_gate_armed", False)
        )
        prior: object = (
            self.__dict__.get(name, _UNSET) if is_guarded_mutation else _UNSET
        )
        object.__setattr__(self, name, value)
        if is_guarded_mutation:
            try:
                self._validate_signoff_gate()
            except SignoffRequired:
                # Roll the assignment back to its prior value (or remove it
                # entirely if it never existed) before re-raising, so the
                # rejected mutation leaves no trace.
                if prior is _UNSET:
                    self.__dict__.pop(name, None)
                else:
                    object.__setattr__(self, name, prior)
                raise


def signoff_gated(
    *,
    status_field: str = "status",
    gated_statuses: Iterable[str],
    required_signoff_fields: Sequence[str] = DEFAULT_REQUIRED_SIGNOFF_FIELDS,
    verbatim_field: Optional[str] = "verbatim_response",
    verbatim_min_length: int = DEFAULT_VERBATIM_MIN_LENGTH,
):
    """Class decorator that turns a dataclass into a sign-off-gated record.

    Equivalent to subclassing :class:`SignoffGatedRecord` and setting the
    configuration attributes, but it also injects the ``_arm_signoff_gate()``
    call so you don't have to write a ``__post_init__`` at all (and if you
    already have one, it runs first, then the gate is armed):

        @dataclass
        @signoff_gated(gated_statuses={"signed_off", "applied", "rolled_back"})
        class GatedAction:
            status: str
            verbatim_response: Optional[str] = None
            responsible_owner: Optional[str] = None

    The decorated class gains :class:`SignoffGatedRecord` as a base, so
    ``isinstance(obj, SignoffGatedRecord)`` holds and ``_validate_signoff_gate``
    is available.
    """
    gated = tuple(gated_statuses)
    required = tuple(required_signoff_fields)

    def decorate(cls):
        # The decorator is applied to the *raw* class, before ``@dataclass``
        # runs (it sits below ``@dataclass`` in source order). We build a new
        # class that adds :class:`SignoffGatedRecord` as a base and carries the
        # original class body — crucially ``__annotations__`` — so the
        # ``@dataclass`` above us still discovers the fields and wires the
        # ``__post_init__`` we inject here. (Reassigning ``__bases__`` in place
        # is rejected by CPython when the deallocator differs, so we rebuild.)
        user_post_init = cls.__dict__.get("__post_init__")

        def __post_init__(self, *args, **kwargs):
            if user_post_init is not None:
                user_post_init(self, *args, **kwargs)
            self._arm_signoff_gate()

        if issubclass(cls, SignoffGatedRecord):
            bases = cls.__bases__
        elif cls.__bases__ == (object,):
            bases = (SignoffGatedRecord,)
        else:
            bases = (*cls.__bases__, SignoffGatedRecord)

        namespace = dict(cls.__dict__)
        # ``mappingproxy`` slot wrappers can't be re-set; keep only real members.
        for slot in ("__dict__", "__weakref__"):
            namespace.pop(slot, None)
        namespace["__annotations__"] = dict(getattr(cls, "__annotations__", {}))
        namespace["_status_field"] = status_field
        namespace["_gated_statuses"] = gated
        namespace["_required_signoff_fields"] = required
        namespace["_verbatim_field"] = verbatim_field
        namespace["_verbatim_min_length"] = verbatim_min_length
        namespace["__post_init__"] = __post_init__

        return type(cls.__name__, bases, namespace)

    return decorate
