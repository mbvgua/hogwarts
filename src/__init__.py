"""
root package of the "hogwarts" application.

keeping this explicit (rather than relying on implicit namespace packages)
means the import graph behaves predictably across environments and gives us a
single obvious place to hang package level metadata.
"""

__version__ = "0.2.0"
