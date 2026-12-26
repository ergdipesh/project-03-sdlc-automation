# Sample request intake application

`intake.validate(payload)` accepts a dictionary and returns the names of invalid
fields. A valid request currently needs a nonblank title. The function raises
`TypeError` for inputs other than dictionaries.
