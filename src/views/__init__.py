"""
the MVC "Views" layer. each view owns one slice of the URL space, parses and
validates incoming form data, delegates the actual work to the service and api
layers and finally hands a context to a jinja2 template.
"""
