"""
helper functions aimed at converting plain ".md" or ".txt" files into nicely
rendered html files
"""

import os

import markdown
from markupsafe import Markup


def render_markdown_to_html(file_path: str | os.PathLike[str]) -> Markup:
    """
    format raw markdown into clean html, ensuring it is properly formatted and
    styled with tags and styling
    """

    with open(file_path, "r", encoding="utf-8") as file:
        content = file.read()

        html_content = markdown.markdown(
            content,
            extensions=["fenced_code", "codehilite", "toc", "extra"],
        )

    return Markup(html_content)
