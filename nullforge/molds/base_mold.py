from collections.abc import Iterator
from typing import Annotated, Any, ClassVar

from pydantic import AfterValidator, BaseModel, ConfigDict


class _UserRefMarker:
    pass


REDACTED_VALUE = "***"
USER_REF = _UserRefMarker()
UserRefs = Annotated[list[str], AfterValidator(lambda v: list(dict.fromkeys(v))), USER_REF]


class BaseMold(BaseModel):
    """Base model class with JSON serialization support for pyinfra."""

    model_config = ConfigDict(extra="forbid")

    _sensitive_fields: ClassVar[tuple[str, ...]] = ()
    """Field names whose values are redacted by `to_json`."""

    @property
    def is_active(self) -> bool:
        raise NotImplementedError(
            f"{type(self).__name__}.is_active must be implemented as @property that "
            "returns True when rune for this mold should be deployed."
        )

    def to_json(self) -> dict[str, Any]:
        """JSON-serializable representation for pyinfra's debug-inventory.

        Uses JSON mode so that complex internal types (e.g. IPvAnyAddress, UUID, enums)
        are serialized to simple primitives (str etc) while keeping rich types inside the model.
        """

        data = self.model_dump(mode="json")
        return self._redact(self, data)

    def iter_user_refs(self, prefix: str = "") -> Iterator[tuple[str, str]]:
        """Yield (field_path, username) for fields annotated with USER_REF."""

        for name, finfo in type(self).model_fields.items():
            path = f"{prefix}.{name}" if prefix else name
            value = getattr(self, name)
            if USER_REF in finfo.metadata:
                for item in value:
                    yield path, item
            elif isinstance(value, BaseMold):
                yield from value.iter_user_refs(path)
            elif isinstance(value, list | tuple):
                for item in value:
                    if isinstance(item, BaseMold):
                        yield from item.iter_user_refs(path)
            elif isinstance(value, dict):
                for key, item in value.items():
                    if isinstance(item, BaseMold):
                        yield from item.iter_user_refs(f"{path}.{key}")

    @classmethod
    def _redact(cls, model: BaseModel, data: dict[str, Any]) -> dict[str, Any]:
        """Redact model's sensitive fields and recurse into nested molds."""

        sensitive = getattr(type(model), "_sensitive_fields", ())
        for key in sensitive:
            if data.get(key):
                data[key] = REDACTED_VALUE

        for name in type(model).model_fields:
            value = getattr(model, name)
            if name in data:
                data[name] = cls._redact_value(value, data[name])
        return data

    @classmethod
    def _redact_value(cls, value: Any, dumped: Any) -> Any:
        """Mirror dumped value against live counterpart, redacting nested molds."""

        # BaseMold or other BaseModel with dict dump: recurse into _redact
        if isinstance(value, BaseModel) and isinstance(dumped, dict):
            return cls._redact(value, dumped)
        if isinstance(value, (list, tuple)) and isinstance(dumped, list):
            return [cls._redact_value(v, d) for v, d in zip(value, dumped)]
        if isinstance(value, dict) and isinstance(dumped, dict):
            return {k: cls._redact_value(value[k], d) for k, d in dumped.items() if k in value}
        return dumped
