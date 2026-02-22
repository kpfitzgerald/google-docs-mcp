"""FastMCP server for Google Docs — read, create, edit, search, share, and comment."""

from fastmcp import FastMCP

from .auth import get_services

mcp = FastMCP("google-docs")

# Lazy-init services
_docs = None
_drive = None


def _get_services():
    """Lazy-initialize Google API service clients."""
    global _docs, _drive
    if _docs is None or _drive is None:
        _docs, _drive = get_services()
    return _docs, _drive


def _extract_text(document: dict) -> str:
    """Extract plain text from a Google Docs document body."""
    body = document.get("body", {})
    content = body.get("content", [])
    parts = []
    for element in content:
        paragraph = element.get("paragraph")
        if not paragraph:
            continue
        for pe in paragraph.get("elements", []):
            text_run = pe.get("textRun")
            if text_run:
                parts.append(text_run.get("content", ""))
    return "".join(parts)


# --- Tools ---


@mcp.tool()
def read_document(document_id: str) -> dict:
    """Read a Google Doc and return its title and full text content.

    Args:
        document_id: The Google Doc ID (from the URL between /d/ and /edit)
    """
    docs, _ = _get_services()
    doc = docs.documents().get(documentId=document_id).execute()
    return {
        "title": doc.get("title", ""),
        "text": _extract_text(doc),
        "document_id": doc.get("documentId"),
    }


@mcp.tool()
def create_document(title: str, body_text: str = "") -> dict:
    """Create a new Google Doc with an optional initial body text.

    Args:
        title: Title for the new document
        body_text: Optional initial text content to insert
    """
    docs, _ = _get_services()
    doc = docs.documents().create(body={"title": title}).execute()
    doc_id = doc["documentId"]

    if body_text:
        docs.documents().batchUpdate(
            documentId=doc_id,
            body={
                "requests": [
                    {"insertText": {"location": {"index": 1}, "text": body_text}}
                ]
            },
        ).execute()

    return {
        "document_id": doc_id,
        "title": title,
        "url": f"https://docs.google.com/document/d/{doc_id}/edit",
    }


@mcp.tool()
def edit_document(
    document_id: str,
    operations: list[dict],
) -> dict:
    """Apply batch edit operations to a Google Doc.

    Each operation is a dict with one of:
      - {"insertText": {"index": <int>, "text": "<string>"}}
      - {"deleteRange": {"startIndex": <int>, "endIndex": <int>}}
      - {"replaceAllText": {"find": "<string>", "replacement": "<string>"}}

    Args:
        document_id: The Google Doc ID
        operations: List of edit operations to apply
    """
    docs, _ = _get_services()
    requests = []
    for op in operations:
        if "insertText" in op:
            requests.append({
                "insertText": {
                    "location": {"index": op["insertText"]["index"]},
                    "text": op["insertText"]["text"],
                }
            })
        elif "deleteRange" in op:
            requests.append({
                "deleteContentRange": {
                    "range": {
                        "startIndex": op["deleteRange"]["startIndex"],
                        "endIndex": op["deleteRange"]["endIndex"],
                    }
                }
            })
        elif "replaceAllText" in op:
            requests.append({
                "replaceAllText": {
                    "containsText": {
                        "text": op["replaceAllText"]["find"],
                        "matchCase": True,
                    },
                    "replaceText": op["replaceAllText"]["replacement"],
                }
            })

    if not requests:
        return {"status": "no valid operations provided"}

    result = docs.documents().batchUpdate(
        documentId=document_id, body={"requests": requests}
    ).execute()
    return {
        "document_id": document_id,
        "replies": len(result.get("replies", [])),
        "status": "ok",
    }


@mcp.tool()
def search_documents(query: str, max_results: int = 20) -> list[dict]:
    """Search Google Docs by name or content keywords.

    Args:
        query: Search query (matches document name and content)
        max_results: Maximum number of results to return (default 20)
    """
    _, drive = _get_services()
    q = f"mimeType='application/vnd.google-apps.document' and fullText contains '{query}'"
    response = drive.files().list(
        q=q,
        pageSize=max_results,
        fields="files(id, name, modifiedTime, webViewLink)",
        orderBy="modifiedTime desc",
    ).execute()
    return [
        {
            "document_id": f["id"],
            "title": f["name"],
            "modified": f.get("modifiedTime"),
            "url": f.get("webViewLink"),
        }
        for f in response.get("files", [])
    ]


@mcp.tool()
def list_documents(max_results: int = 20) -> list[dict]:
    """List recent Google Docs, ordered by last modified.

    Args:
        max_results: Maximum number of documents to return (default 20)
    """
    _, drive = _get_services()
    response = drive.files().list(
        q="mimeType='application/vnd.google-apps.document'",
        pageSize=max_results,
        fields="files(id, name, modifiedTime, webViewLink)",
        orderBy="modifiedTime desc",
    ).execute()
    return [
        {
            "document_id": f["id"],
            "title": f["name"],
            "modified": f.get("modifiedTime"),
            "url": f.get("webViewLink"),
        }
        for f in response.get("files", [])
    ]


@mcp.tool()
def share_document(
    document_id: str,
    email: str,
    role: str = "writer",
    send_notification: bool = True,
) -> dict:
    """Share a Google Doc with a user.

    Args:
        document_id: The Google Doc ID
        email: Email address of the person to share with
        role: Permission role — "reader", "commenter", or "writer" (default "writer")
        send_notification: Whether to send an email notification (default True)
    """
    _, drive = _get_services()
    permission = {"type": "user", "role": role, "emailAddress": email}
    result = drive.permissions().create(
        fileId=document_id,
        body=permission,
        sendNotificationEmail=send_notification,
    ).execute()
    return {
        "document_id": document_id,
        "shared_with": email,
        "role": role,
        "permission_id": result.get("id"),
    }


@mcp.tool()
def read_comments(document_id: str) -> list[dict]:
    """Read all comments on a Google Doc.

    Args:
        document_id: The Google Doc ID
    """
    _, drive = _get_services()
    response = drive.comments().list(
        fileId=document_id,
        fields="comments(id, author/displayName, content, resolved, createdTime, quotedFileContent/value)",
    ).execute()
    return [
        {
            "id": c["id"],
            "author": c.get("author", {}).get("displayName"),
            "content": c.get("content"),
            "resolved": c.get("resolved", False),
            "created": c.get("createdTime"),
            "quoted_text": c.get("quotedFileContent", {}).get("value"),
        }
        for c in response.get("comments", [])
    ]


@mcp.tool()
def add_comment(document_id: str, content: str, quoted_text: str = "") -> dict:
    """Add a comment to a Google Doc.

    Args:
        document_id: The Google Doc ID
        content: The comment text
        quoted_text: Optional text in the document to anchor the comment to
    """
    _, drive = _get_services()
    body: dict = {"content": content}
    if quoted_text:
        body["quotedFileContent"] = {"mimeType": "text/plain", "value": quoted_text}
    result = drive.comments().create(
        fileId=document_id, body=body, fields="id,content,createdTime"
    ).execute()
    return {
        "comment_id": result.get("id"),
        "content": result.get("content"),
        "created": result.get("createdTime"),
    }


def main():
    """Run the MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
