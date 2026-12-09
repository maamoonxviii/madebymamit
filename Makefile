.PHONY: hooks test scan

hooks:   ## switch on the pre-commit secret scan (once per clone)
	git config core.hooksPath .githooks

test:    ## run all tests (needs Docker for the database tests)
	python3 -m unittest discover -s tests -v

scan:    ## scan every tracked file for secrets
	git ls-files -z | xargs -0 python3 tools/secret_scan.py
