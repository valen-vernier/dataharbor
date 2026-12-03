"""Pydantic schema for per-source data contracts (YAML)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ColumnType = Literal[
    "string",
    "text",
    "email",
    "integer",
    "bigint",
    "decimal",
    "numeric",
    "float",
    "number",
    "date",
    "timestamp",
    "datetime",
    "boolean",
    "cuit",
    "dni",
    "phone",
]


class ColumnContract(BaseModel):
    """Contract for a single source column."""

    model_config = ConfigDict(extra="forbid")

    name: str
    type: ColumnType = "string"
    required: bool = True
    nullable: bool = True
    pattern: str | None = None
    max_null_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("column name must not be blank")
        return value


class SourceContract(BaseModel):
    """Contract for a source entity."""

    model_config = ConfigDict(extra="forbid")

    source: str
    entity: str
    description: str | None = None
    primary_key: list[str] = Field(default_factory=list)
    watermark: str | None = None
    on_drift: Literal["fail", "warn"] = "warn"
    allow_extra_columns: bool = True
    columns: list[ColumnContract]

    @field_validator("columns")
    @classmethod
    def _unique_columns(cls, value: list[ColumnContract]) -> list[ColumnContract]:
        names = [column.name for column in value]
        if len(names) != len(set(names)):
            raise ValueError("duplicate column names in contract")
        return value

    def column(self, name: str) -> ColumnContract | None:
        """Return the contract for ``name`` or ``None``."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    @property
    def required_columns(self) -> list[str]:
        """Names of columns that must be present in every batch."""
        return [column.name for column in self.columns if column.required]
