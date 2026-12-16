"""AutoInfra technical reference generator.

Content (what the documents say) lives in the ``content_*`` modules as plain data built from
``model``; ``render`` turns that data into PDFs with ReportLab. Nothing in the content modules
knows about page layout, and nothing in the renderer knows about bearings.
"""
