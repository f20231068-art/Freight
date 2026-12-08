.PHONY: setup migrate test lint api web demo start gmail
setup migrate test lint api web demo start gmail:
	python tasks.py $@
