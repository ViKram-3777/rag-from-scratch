from app.schemas.retrieval import MetadataFilter


def build_document_filter(f: MetadataFilter | None, kb_id: int) -> tuple[str | None, dict]:
    """Return (subquery, params) selecting the allowed document ids, or (None, {}) if there is no filter.

    User-supplied values are only ever bound parameters; the SQL text contains no user input.
    """
    if f is None:
        return None, {}
    conds = ["d.kb_id = :kb"]
    params: dict = {"kb": kb_id}
    if f.file_types:
        conds.append("d.file_type = ANY(CAST(:f_types AS text[]))")
        params["f_types"] = [t.lower().lstrip(".") for t in f.file_types]
    if f.doc_classes:
        conds.append("d.doc_class = ANY(CAST(:f_classes AS text[]))")
        params["f_classes"] = list(f.doc_classes)
    if f.document_ids:
        conds.append("d.id = ANY(CAST(:f_docs AS int[]))")
        params["f_docs"] = list(f.document_ids)
    for i, (key, value) in enumerate((f.meta or {}).items()):
        conds.append(
            f"EXISTS (SELECT 1 FROM document_metadata m{i} WHERE m{i}.document_id = d.id "
            f"AND m{i}.key = :mk{i} AND lower(m{i}.value) = lower(:mv{i}))"
        )
        params[f"mk{i}"], params[f"mv{i}"] = key, value
    if f.uploaded_after:
        conds.append("d.created_at >= :f_after")
        params["f_after"] = f.uploaded_after
    if f.uploaded_before:
        conds.append("d.created_at < :f_before")
        params["f_before"] = f.uploaded_before
    if f.created_after or f.created_before:
        c = ["mc.document_id = d.id", "mc.key = 'created_date'"]
        if f.created_after:
            c.append("mc.value >= :f_c_after")
            params["f_c_after"] = f.created_after.isoformat()
        if f.created_before:
            c.append("mc.value <= :f_c_before")
            params["f_c_before"] = f.created_before.isoformat()
        conds.append("EXISTS (SELECT 1 FROM document_metadata mc WHERE " + " AND ".join(c) + ")")
    if len(conds) == 1:
        return None, {}
    return "SELECT d.id FROM documents d WHERE " + " AND ".join(conds), params