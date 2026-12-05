"""Bounded previews in Zed's table format and standard Jupyter MIME types."""

from html import escape

TABLE = "application/vnd.dataresource+json"
MAX_ROWS = 20
MAX_COLS = 12
MAX_CELL_TEXT = 80


def clip(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def table_preview(runtime, value, shape):
    rows, cols = shape[-2:]
    row_count, col_count = min(MAX_ROWS, rows), min(MAX_COLS, cols)
    headers = ["Row", *map(str, range(col_count))]
    data = []
    for row in range(row_count):
        cells = [str(row)]
        for col in range(col_count):
            with runtime.item(value, row * cols + col) as item:
                # Keep table cells single-line and retain the value's BQN notation.
                text = runtime.format(item, budget=48)
                escaped = text.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
                cells.append(clip(escaped, MAX_CELL_TEXT))
        data.append(cells)

    notes = ["Shape " + " × ".join(map(str, shape))]
    if len(shape) > 2:
        notes.append("leading indices " + ", ".join("0" for _ in shape[:-2]))
    if (rows, cols) != (row_count, col_count):
        notes.append(f"first {row_count} of {rows} rows, {col_count} of {cols} columns")
    return headers, data, " · ".join(notes)


def display(runtime, value, *, label=None):
    shape = runtime.shape(value)
    plain = clip(runtime.format(value), 32_768)
    data = {"text/plain": plain}
    metadata = {"bqn": {"shape": list(shape)}} if shape is not None else {}

    if shape and len(shape) >= 2 and all(shape):
        headers, rows, caption = table_preview(runtime, value, shape)
        if plain.startswith("[array, shape "):
            data["text/plain"] = caption + "\n" + "\n".join("  ".join(row) for row in rows)
        if label is not None:
            caption = f"{label} · {caption}"
        metadata["bqn"]["caption"] = caption
        data[TABLE] = {
            "schema": {"fields": [{"name": h, "type": "string"} for h in headers]},
            "data": [dict(zip(headers, row)) for row in rows],
        }
        head = "".join(f"<th>{escape(h)}</th>" for h in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
            for row in rows
        )
        data["text/html"] = f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    if label is not None:
        data["text/plain"] = f"{label}\n{data['text/plain']}"
    return {"data": data, "metadata": metadata}
