"""Explicit immutable policy objects and a pinned policy registry."""
from dataclasses import dataclass
from dataclasses import replace
from types import MappingProxyType
from .enums import Surface
from .models import ValidationPolicy


class InvalidConfiguration(ValueError):
    pass


def make_policy(*, version, max_envelope_bytes, max_record_count, max_page_count,
                max_string_length, max_nesting_depth, max_age_seconds_by_surface,
                future_skew_seconds, max_cross_surface_skew_seconds,
                allow_sequence_gaps, accepted_schema_versions,
                broker_origin_required, allow_synthetic_class_a_verification=False):
    numeric = (max_envelope_bytes, max_record_count, max_page_count, max_string_length,
               max_nesting_depth, future_skew_seconds, max_cross_surface_skew_seconds)
    if not isinstance(version, str) or not version.strip() or any(type(x) is not int or x <= 0 for x in numeric):
        raise InvalidConfiguration("policy identifiers and resource limits must be explicit positive values")
    if future_skew_seconds < 0 or max_cross_surface_skew_seconds < 0:
        raise InvalidConfiguration("time tolerances cannot be negative")
    expected = {s.value for s in Surface}
    if not isinstance(max_age_seconds_by_surface, dict) or set(max_age_seconds_by_surface) != expected:
        raise InvalidConfiguration("freshness must be explicit for each required evidence surface")
    if any(type(v) is not int or v <= 0 for v in max_age_seconds_by_surface.values()):
        raise InvalidConfiguration("surface freshness thresholds must be positive integer seconds")
    if type(allow_sequence_gaps) is not bool or type(broker_origin_required) is not bool or type(allow_synthetic_class_a_verification) is not bool:
        raise InvalidConfiguration("policy flags must be explicit booleans")
    if not isinstance(accepted_schema_versions, tuple) or not accepted_schema_versions or any(not isinstance(x, str) or not x for x in accepted_schema_versions):
        raise InvalidConfiguration("accepted schema versions must be explicit")
    if allow_sequence_gaps:
        raise InvalidConfiguration("sequence gaps are not supported by this implementation")
    if allow_synthetic_class_a_verification and broker_origin_required:
        raise InvalidConfiguration("synthetic keys cannot satisfy a broker-origin requirement")
    return ValidationPolicy(version, max_envelope_bytes, max_record_count, max_page_count,
        max_string_length, max_nesting_depth, MappingProxyType(dict(max_age_seconds_by_surface)),
        future_skew_seconds, max_cross_surface_skew_seconds, allow_sequence_gaps,
        accepted_schema_versions, broker_origin_required, allow_synthetic_class_a_verification)


class PolicyRegistry:
    """Trusted composition-time policy registry; validation cannot override thresholds."""
    def __init__(self, policies):
        if not isinstance(policies, (tuple, list)) or not policies:
            raise InvalidConfiguration("at least one pinned policy is required")
        by_version = {}
        for p in policies:
            if not isinstance(p, ValidationPolicy):
                raise InvalidConfiguration("invalid policy object")
            expected_surfaces = {s.value for s in Surface}
            ages = p.max_age_seconds_by_surface
            numeric = (p.max_envelope_bytes, p.max_record_count, p.max_page_count,
                       p.max_string_length, p.max_nesting_depth)
            if (not isinstance(p.version, str) or not p.version or any(type(x) is not int or x <= 0 for x in numeric)
                    or type(p.future_skew_seconds) is not int or p.future_skew_seconds < 0
                    or type(p.max_cross_surface_skew_seconds) is not int or p.max_cross_surface_skew_seconds < 0
                    or not isinstance(ages, dict) and not hasattr(ages, "items")
                    or set(ages) != expected_surfaces
                    or any(type(v) is not int or v <= 0 for v in ages.values())
                    or p.allow_sequence_gaps is not False
                    or type(p.broker_origin_required) is not bool
                    or type(p.allow_synthetic_class_a_verification) is not bool
                    or (p.allow_synthetic_class_a_verification and p.broker_origin_required)
                    or not isinstance(p.accepted_schema_versions, tuple) or not p.accepted_schema_versions):
                raise InvalidConfiguration("policy contains invalid or permissive values")
            if p.version in by_version:
                raise InvalidConfiguration("duplicate policy version")
            by_version[p.version] = replace(p, max_age_seconds_by_surface=MappingProxyType(dict(ages)))
        self._policies = MappingProxyType(by_version)

    def get(self, version):
        try:
            return self._policies[version]
        except (KeyError, TypeError) as exc:
            raise InvalidConfiguration("unknown validation policy version") from exc


def reference_policy():
    """Strict offline policy for fixtures; not approved for a production decision."""
    return make_policy(version="offline-synthetic-v1", max_envelope_bytes=1_048_576,
        max_record_count=10_000, max_page_count=1_000, max_string_length=4_096,
        max_nesting_depth=32, max_age_seconds_by_surface={s.value: 60 for s in Surface},
        future_skew_seconds=2, max_cross_surface_skew_seconds=5,
        allow_sequence_gaps=False, accepted_schema_versions=("1.0",),
        broker_origin_required=False, allow_synthetic_class_a_verification=False)
