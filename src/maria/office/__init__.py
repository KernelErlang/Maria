"""Documents Maria makes for the user: presentations, documents, spreadsheets, quizzes, email drafts and events."""

PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Served as downloads with their real type (never shown inside her window, so a made page cannot run there).
MADE_TYPES = frozenset({PPTX_MIME, DOCX_MIME, XLSX_MIME, "text/html", "text/calendar", "message/rfc822"})
