def write_export(path, rows, verify=True):
    text = "\n".join(rows)
    path.write_text(text, encoding="utf-8")
    if verify and path.read_text(encoding="utf-8") != text:
        raise OSError("the export was not written completely")
    return len(rows)


def write_draft(path, rows):
    return write_export(path, rows, verify=False)
