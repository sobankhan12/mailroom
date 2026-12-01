class DataFileError(Exception):
    # A mistake that stops everything: no file, the wrong columns, or a bad run date.
    pass
