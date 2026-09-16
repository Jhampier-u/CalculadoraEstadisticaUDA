# Comodidad para entornos POSIX. La lógica vive en tasks.py, que funciona
# igual en Windows. Si cambias una tarea, cámbiala allí.

PY ?= python

.PHONY: ayuda instalar instalar-app formatear revisar probar integracion validar cobertura contrato vulnerabilidades limpiar todo

ayuda:
	@$(PY) tasks.py

instalar instalar-app formatear revisar probar integracion validar cobertura contrato vulnerabilidades limpiar todo:
	@$(PY) tasks.py $@
