"""
the MVC "C" layer. each controller owns one slice of the URL space, parses and
validates incoming form data, delegates the actual work to the service layer
and finally hands a context to a jinja2 template.
"""
