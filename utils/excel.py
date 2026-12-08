from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Sequence
from copy import copy
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Generic, Literal, TypeVar

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

RowT = TypeVar("RowT")

AlignType = Literal["left", "center", "right"]

_INVALID_SHEET_CHARS = re.compile(r"[:\\/?*\[\]]")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class CellStyle:
    """Cell styling for openpyxl; reuse via presets or custom instances."""

    font: Font | None = None
    fill: PatternFill | None = None
    border: Border | None = None
    alignment: Alignment | None = None
    number_format: str | None = None


class ExcelStyles:
    """Shared style presets for Excel report export."""

    FONT_FAMILY = "Times New Roman"

    THIN_SIDE = Side(style="thin", color="000000")
    MEDIUM_SIDE = Side(style="medium", color="000000")

    THIN_BORDER = Border(
        left=THIN_SIDE,
        right=THIN_SIDE,
        top=THIN_SIDE,
        bottom=THIN_SIDE,
    )
    HEADER_BORDER = Border(
        left=THIN_SIDE,
        right=THIN_SIDE,
        top=MEDIUM_SIDE,
        bottom=MEDIUM_SIDE,
    )

    TITLE_FONT = Font(name=FONT_FAMILY, size=14, bold=True, color="0F172A")
    SUBTITLE_FONT = Font(name=FONT_FAMILY, size=11, italic=True, color="475569")
    FILTER_LABEL_FONT = Font(name=FONT_FAMILY, size=11, bold=True, color="1E293B")
    FILTER_VALUE_FONT = Font(name=FONT_FAMILY, size=11, bold=False, color="0F172A")
    HEADER_FONT = Font(name=FONT_FAMILY, size=11, bold=True, color="0F172A")
    DATA_FONT = Font(name=FONT_FAMILY, size=11, bold=False, color="0F172A")
    DATA_BOLD_FONT = Font(name=FONT_FAMILY, size=11, bold=True, color="0F172A")

    HEADER_FILL = PatternFill(
        fill_type="solid", start_color="E2E8F0", end_color="E2E8F0"
    )
    SUBHEADER_FILL = PatternFill(
        fill_type="solid", start_color="F1F5F9", end_color="F1F5F9"
    )

    ALIGN_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ALIGN_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ALIGN_RIGHT = Alignment(horizontal="right", vertical="center", wrap_text=True)

    TITLE = CellStyle(font=TITLE_FONT, alignment=ALIGN_CENTER)
    SUBTITLE = CellStyle(font=SUBTITLE_FONT, alignment=ALIGN_CENTER)
    FILTER_LABEL = CellStyle(font=FILTER_LABEL_FONT, alignment=ALIGN_LEFT)
    FILTER_VALUE = CellStyle(font=FILTER_VALUE_FONT, alignment=ALIGN_LEFT)
    HEADER = CellStyle(
        font=HEADER_FONT,
        fill=HEADER_FILL,
        border=THIN_BORDER,
        alignment=ALIGN_CENTER,
    )
    CELL_LEFT = CellStyle(font=DATA_FONT, border=THIN_BORDER, alignment=ALIGN_LEFT)
    CELL_CENTER = CellStyle(font=DATA_FONT, border=THIN_BORDER, alignment=ALIGN_CENTER)
    CELL_RIGHT = CellStyle(font=DATA_FONT, border=THIN_BORDER, alignment=ALIGN_RIGHT)


@dataclass(frozen=True)
class ExcelFilterItem:
    """One filter label/value row at the top of a sheet."""

    label: str
    value: str | None = None
    default_display: str = _("All")

    @property
    def display_value(self) -> str:
        if self.value is None:
            return self.default_display
        text = str(self.value).strip()
        return text or self.default_display


@dataclass(frozen=True)
class ExcelTitleBlock:
    """Merged title block at the top of a sheet."""

    title: str
    subtitle: str | None = None
    style: CellStyle = ExcelStyles.TITLE
    subtitle_style: CellStyle = ExcelStyles.SUBTITLE
    row_span: int = 1
    height: float | None = 28.0
    subtitle_height: float | None = 20.0


@dataclass(frozen=True)
class ExcelColumn(Generic[RowT]):
    """Type-safe column (or two-level column group) in an Excel table."""

    key: str
    header: str
    width: float | None = None
    accessor: Callable[[RowT, int], Any] | str | None = None
    align: AlignType = "left"
    number_format: str | None = None
    wrap_text: bool = True
    header_style: CellStyle | None = None
    cell_style: CellStyle | Callable[[RowT, Any], CellStyle | None] | None = None
    children: Sequence[ExcelColumn[RowT]] = ()


@dataclass(frozen=True)
class ExcelSheetConfig(Generic[RowT]):
    """Type-safe configuration for one Excel worksheet."""

    name: str
    columns: Sequence[ExcelColumn[RowT]]
    rows: Iterable[RowT] = ()
    title: ExcelTitleBlock | str | None = None
    filters: Sequence[ExcelFilterItem] = ()
    freeze_header: bool = True
    auto_filter: bool = False
    header_row_height: float = 28.0
    min_row_height: float = 24.0
    max_row_height: float = 409.0
    template_path: str | Path | None = None


@dataclass(frozen=True)
class ExcelWorkbookConfig:
    """Configuration for a multi-sheet Excel workbook."""

    sheets: Sequence[ExcelSheetConfig[Any]] = field(default_factory=tuple)


def sanitize_sheet_title(name: str) -> str:
    cleaned = _INVALID_SHEET_CHARS.sub(" ", name).strip() or "Sheet1"
    return cleaned[:31]


def excel_safe_value(value: Any) -> Any:
    """Normalize Python/Django values and block Excel formula injection."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        # Excel has no timezone: convert to local time, then drop tzinfo.
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.replace(tzinfo=None)
    if isinstance(value, (bool, int, float)):
        return value
    # Coerce lazy translation and other Django types to plain str for openpyxl.
    if (
        not isinstance(value, str)
        and hasattr(value, "__str__")
        and type(value).__module__.startswith("django.")
    ):
        value = str(value)
    if isinstance(value, str) and value.lstrip().startswith(_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def apply_cell_style(cell, style: CellStyle) -> None:
    if style.font is not None:
        cell.font = copy(style.font)
    if style.fill is not None:
        cell.fill = copy(style.fill)
    if style.border is not None:
        cell.border = copy(style.border)
    if style.alignment is not None:
        cell.alignment = copy(style.alignment)
    if style.number_format is not None:
        cell.number_format = style.number_format


def write_merged_title(
    ws: Worksheet,
    *,
    row: int,
    start_col: int,
    end_col: int,
    text: str,
    end_row: int | None = None,
    row_span: int = 1,
    style: CellStyle = ExcelStyles.TITLE,
    height: float | None = 28.0,
) -> int:
    """Merge title cells (multi-row/column), center, then set the value."""
    resolved_end_row = end_row if end_row is not None else row + max(1, row_span) - 1
    if resolved_end_row > row or end_col > start_col:
        ws.merge_cells(
            start_row=row,
            start_column=start_col,
            end_row=resolved_end_row,
            end_column=end_col,
        )
    for r in range(row, resolved_end_row + 1):
        for c in range(start_col, end_col + 1):
            apply_cell_style(ws.cell(row=r, column=c), style)
        if height is not None:
            ws.row_dimensions[r].height = height
    ws.cell(row=row, column=start_col).value = excel_safe_value(text)
    return resolved_end_row + 1


def write_filter_rows(
    ws: Worksheet,
    *,
    start_row: int,
    filters: Sequence[ExcelFilterItem],
    label_col: int = 1,
    label_end_col: int | None = None,
    value_col: int = 2,
    value_end_col: int | None = None,
    label_style: CellStyle = ExcelStyles.FILTER_LABEL,
    value_style: CellStyle = ExcelStyles.FILTER_VALUE,
    row_height: float = 22.0,
) -> int:
    """Write filter rows (label + value); return the next row after the block."""
    row = start_row
    resolved_label_end = (
        label_end_col if label_end_col and label_end_col > label_col else label_col
    )
    resolved_value_col = max(value_col, resolved_label_end + 1)
    resolved_value_end = (
        value_end_col
        if value_end_col and value_end_col > resolved_value_col
        else resolved_value_col
    )
    for item in filters:
        label_text = f"{item.label}:"
        ws.cell(row=row, column=label_col, value=label_text)
        if resolved_label_end > label_col:
            ws.merge_cells(
                start_row=row,
                start_column=label_col,
                end_row=row,
                end_column=resolved_label_end,
            )
        for col in range(label_col, resolved_label_end + 1):
            apply_cell_style(ws.cell(row=row, column=col), label_style)

        ws.cell(row=row, column=resolved_value_col, value=item.display_value)
        if resolved_value_end > resolved_value_col:
            ws.merge_cells(
                start_row=row,
                start_column=resolved_value_col,
                end_row=row,
                end_column=resolved_value_end,
            )
        for col in range(resolved_value_col, resolved_value_end + 1):
            apply_cell_style(ws.cell(row=row, column=col), value_style)
        ws.row_dimensions[row].height = row_height
        row += 1
    return row


def _flatten_leaf_columns(
    columns: Sequence[ExcelColumn[RowT]],
) -> list[ExcelColumn[RowT]]:
    leaves: list[ExcelColumn[RowT]] = []
    for col in columns:
        if col.children:
            leaves.extend(_flatten_leaf_columns(col.children))
        else:
            leaves.append(col)
    return leaves


def _resolve_column_width(
    col: ExcelColumn[Any],
    *,
    auto_filter: bool = False,
    sample_max_len: int = 0,
) -> float:
    if col.width is not None:
        return col.width
    header_len = max((len(line) for line in col.header.splitlines()), default=0)
    filter_pad = 6 if auto_filter else 4
    base = header_len + filter_pad
    content_width = min(42, sample_max_len + 4) if col.wrap_text else min(50, sample_max_len + 4)
    min_width = 10.0 if auto_filter else 8.0
    max_width = 42.0 if col.wrap_text else 50.0
    return max(min_width, min(max_width, float(max(base, content_width))))


def write_table_headers(
    ws: Worksheet,
    *,
    start_row: int,
    columns: Sequence[ExcelColumn[RowT]],
    default_style: CellStyle = ExcelStyles.HEADER,
    row_height: float = 28.0,
    auto_filter: bool = False,
    auto_filter_end_row: int | None = None,
) -> tuple[int, list[ExcelColumn[RowT]]]:
    """Write table headers (one or two levels); return `(next_row, leaf_columns)`."""
    has_groups = any(bool(col.children) for col in columns)
    leaf_columns = _flatten_leaf_columns(columns)

    if not has_groups:
        for col_idx, col in enumerate(leaf_columns, start=1):
            cell = ws.cell(row=start_row, column=col_idx, value=col.header)
            apply_cell_style(cell, col.header_style or default_style)
            ws.column_dimensions[get_column_letter(col_idx)].width = (
                _resolve_column_width(col, auto_filter=auto_filter)
            )
        ws.row_dimensions[start_row].height = row_height
        next_row = start_row + 1
    else:
        sub_row = start_row + 1
        col_cursor = 1
        for col in columns:
            style = col.header_style or default_style
            if col.children:
                span = len(col.children)
                end_col = col_cursor + span - 1
                ws.cell(row=start_row, column=col_cursor, value=col.header)
                if end_col > col_cursor:
                    ws.merge_cells(
                        start_row=start_row,
                        start_column=col_cursor,
                        end_row=start_row,
                        end_column=end_col,
                    )
                for c in range(col_cursor, end_col + 1):
                    apply_cell_style(ws.cell(row=start_row, column=c), style)
                for child in col.children:
                    child_cell = ws.cell(row=sub_row, column=col_cursor, value=child.header)
                    apply_cell_style(child_cell, child.header_style or style)
                    ws.column_dimensions[get_column_letter(col_cursor)].width = (
                        _resolve_column_width(child, auto_filter=auto_filter)
                    )
                    col_cursor += 1
            else:
                ws.cell(row=start_row, column=col_cursor, value=col.header)
                ws.merge_cells(
                    start_row=start_row,
                    start_column=col_cursor,
                    end_row=sub_row,
                    end_column=col_cursor,
                )
                apply_cell_style(ws.cell(row=start_row, column=col_cursor), style)
                apply_cell_style(ws.cell(row=sub_row, column=col_cursor), style)
                ws.column_dimensions[get_column_letter(col_cursor)].width = (
                    _resolve_column_width(col, auto_filter=auto_filter)
                )
                col_cursor += 1

        ws.row_dimensions[start_row].height = row_height
        ws.row_dimensions[sub_row].height = row_height
        next_row = sub_row + 1

    if auto_filter and leaf_columns:
        filter_row = next_row - 1
        end_row = max(filter_row, auto_filter_end_row or filter_row)
        ws.auto_filter.ref = (
            f"A{filter_row}:{get_column_letter(len(leaf_columns))}{end_row}"
        )

    return next_row, leaf_columns


def _resolve_cell_value(row: Any, col: ExcelColumn[Any], row_index: int) -> Any:
    accessor = col.accessor
    if callable(accessor):
        return accessor(row, row_index)
    attr = accessor if isinstance(accessor, str) else col.key
    if isinstance(row, dict):
        return row.get(attr)
    return getattr(row, attr, None)


def _wrapped_line_count(value: Any, col_width: float) -> int:
    if value is None:
        return 1
    text = str(value).strip()
    if not text:
        return 1
    chars_per_line = max(5, int(col_width * 0.88 + 0.5))
    lines = 0
    for para in text.split("\n"):
        lines += max(1, math.ceil(len(para or " ") / chars_per_line))
    return lines


def _default_cell_style(align: AlignType, wrap_text: bool) -> CellStyle:
    alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap_text)
    return CellStyle(
        font=ExcelStyles.DATA_FONT,
        border=ExcelStyles.THIN_BORDER,
        alignment=alignment,
    )


def fill_table_rows(
    ws: Worksheet,
    *,
    start_row: int,
    columns: Sequence[ExcelColumn[RowT]],
    rows: Iterable[RowT],
    min_row_height: float = 24.0,
    max_row_height: float = 409.0,
    auto_filter: bool = False,
) -> int:
    """Fill table rows from `start_row` with styles, dynamic width, and wrapped row height."""
    current_row = start_row
    max_lens = [0 for _ in columns]
    buffered_rows: list[list[tuple[Any, Any]]] = []

    for row_index, item in enumerate(rows, start=1):
        row_values: list[tuple[Any, Any]] = []
        for col_idx, col in enumerate(columns):
            raw_value = _resolve_cell_value(item, col, row_index)
            safe_value = excel_safe_value(raw_value)
            row_values.append((raw_value, safe_value))
            if col.width is None and safe_value not in (None, ""):
                val_len = max(
                    (len(line) for line in str(safe_value).splitlines()), default=0
                )
                if val_len > max_lens[col_idx]:
                    max_lens[col_idx] = val_len
        buffered_rows.append(row_values)

    resolved_widths: list[float] = []
    for col_idx, col in enumerate(columns, start=1):
        width = _resolve_column_width(
            col,
            auto_filter=auto_filter,
            sample_max_len=max_lens[col_idx - 1],
        )
        ws.column_dimensions[get_column_letter(col_idx)].width = width
        resolved_widths.append(width)

    rows_list = list(rows) if not isinstance(rows, Sequence) else rows
    for row_idx_zero, (item, row_values) in enumerate(zip(rows_list, buffered_rows)):
        max_lines = 1
        for col_idx, (col, (raw_value, safe_value)) in enumerate(
            zip(columns, row_values), start=1
        ):
            cell = ws.cell(row=current_row, column=col_idx, value=safe_value)
            custom_style = (
                col.cell_style(item, raw_value)
                if callable(col.cell_style)
                else col.cell_style
            )
            style = custom_style or _default_cell_style(col.align, col.wrap_text)
            apply_cell_style(cell, style)
            if col.number_format:
                cell.number_format = col.number_format

            if col.wrap_text:
                max_lines = max(
                    max_lines,
                    _wrapped_line_count(safe_value, resolved_widths[col_idx - 1]),
                )

        ws.row_dimensions[current_row].height = min(
            max_row_height, max(min_row_height, max_lines * 15.0 + 8.0)
        )
        current_row += 1
    return current_row


def populate_sheet(ws: Worksheet, config: ExcelSheetConfig[RowT]) -> Worksheet:
    """Apply full sheet config (title, filters, header, rows) to `ws`."""
    ws.title = sanitize_sheet_title(config.name)
    leaf_columns = _flatten_leaf_columns(config.columns)
    total_cols = max(1, len(leaf_columns))
    current_row = 1

    if config.title is not None:
        title_block = (
            ExcelTitleBlock(title=config.title)
            if isinstance(config.title, str)
            else config.title
        )
        current_row = write_merged_title(
            ws,
            row=current_row,
            start_col=1,
            end_col=total_cols,
            text=title_block.title,
            row_span=title_block.row_span,
            style=title_block.style,
            height=title_block.height,
        )
        if title_block.subtitle:
            current_row = write_merged_title(
                ws,
                row=current_row,
                start_col=1,
                end_col=total_cols,
                text=title_block.subtitle,
                style=title_block.subtitle_style,
                height=title_block.subtitle_height,
            )

    if config.filters:
        label_end = 2 if total_cols >= 3 else 1
        current_row = write_filter_rows(
            ws,
            start_row=current_row,
            filters=config.filters,
            label_col=1,
            label_end_col=label_end,
            value_col=label_end + 1,
            value_end_col=total_cols if total_cols > label_end + 1 else None,
        )

    if config.title is not None or config.filters:
        current_row += 1

    header_start_row = current_row
    rows_materialized = (
        config.rows if isinstance(config.rows, Sequence) else list(config.rows)
    )
    data_start_row, resolved_leaves = write_table_headers(
        ws,
        start_row=header_start_row,
        columns=config.columns,
        row_height=config.header_row_height,
        auto_filter=config.auto_filter,
    )
    last_row_after = fill_table_rows(
        ws,
        start_row=data_start_row,
        columns=resolved_leaves,
        rows=rows_materialized,
        min_row_height=config.min_row_height,
        max_row_height=config.max_row_height,
        auto_filter=config.auto_filter,
    )

    if config.freeze_header:
        ws.freeze_panes = f"A{data_start_row}"
    if config.auto_filter and resolved_leaves:
        last_col_letter = get_column_letter(len(resolved_leaves))
        end_row = max(data_start_row - 1, last_row_after - 1)
        ws.auto_filter.ref = f"A{data_start_row - 1}:{last_col_letter}{end_row}"

    return ws


def export_excel_buffer(
    config: ExcelWorkbookConfig | ExcelSheetConfig[Any],
) -> BytesIO:
    """Build a workbook from config and write it to a seek(0) `BytesIO`."""
    sheets = (
        config.sheets if isinstance(config, ExcelWorkbookConfig) else (config,)
    )
    if not sheets:
        raise ValueError(_("ExcelWorkbookConfig must contain at least one sheet."))

    first_template = sheets[0].template_path
    wb = load_workbook(str(first_template)) if first_template else Workbook()

    for index, sheet_cfg in enumerate(sheets):
        ws = wb.active if index == 0 else wb.create_sheet()
        populate_sheet(ws, sheet_cfg)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer
