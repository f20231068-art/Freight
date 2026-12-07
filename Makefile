.PHONY: setup migrate test lint api web
setup migrate test lint api web:
	python tasks.py $@
