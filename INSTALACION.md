# Como instalar SIN OJOS

Estas instrucciones sirven para Windows despues de descargar el proyecto.

## 1. Entrar al proyecto

Abre una terminal en la carpeta `eyeless` y entra a la carpeta del juego:

```powershell
cd sin_ojos
```

A partir de este punto, todos los comandos se ejecutan desde esa carpeta.

## 2. Comprobar Python

Necesitas tener Python 3 instalado:

```powershell
python --version
```

Si `python` no funciona, prueba:

```powershell
py --version
```

Cuando uses `py`, sustituye `python` por `py` en los comandos restantes.

## 3. Crear un entorno virtual

```powershell
python -m venv .venv
```

Activalo en PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Si PowerShell bloquea la activacion, puedes abrir el terminal como administrador y ejecutar:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Luego vuelve a ejecutar el comando de activacion.

Tambien puedes usar el entorno virtual sin activarlo:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 4. Instalar las dependencias

Con el entorno virtual activado:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Esto instala pygame, numpy y moderngl.

## 5. Ejecutar el juego

```powershell
python main.py
```

Comandos opcionales:

```powershell
python main.py --dificultad facil
python main.py --dificultad medio
python main.py --dificultad dificil
python main.py --semilla 42
python main.py --debug
python main.py --silencio
python main.py --software
```

`--software` fuerza el renderizador por CPU si hay problemas con OpenGL.

## 6. Desactivar el entorno virtual

```powershell
deactivate
```
