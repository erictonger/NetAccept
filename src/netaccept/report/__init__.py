"""报告引擎：HTML / Markdown / 邮件摘要，支持 internal 与 customer 两种受众。"""
from .render import render_email, render_html, render_markdown, write_reports

__all__ = ["render_html", "render_markdown", "render_email", "write_reports"]
