# scripts/servidor

Lo que solo se usa en el servidor (la VM de Proxmox), no en WSL. La guía completa, paso a paso, está en [docs/despliegue-vm.md](../../docs/despliegue-vm.md); lo que tiene que configurar Oráculo, en [docs/gateway-oraculo.md](../../docs/gateway-oraculo.md).

| Archivo | Para qué |
|---|---|
| `transcriptor.service.template` | Servicio de systemd: levanta el transcriptor (`make up`) al encender la VM y lo baja al apagarla. |
| `sudoers-transcriptor.template` | Permisos mínimos de administrador: solo arrancar, detener, reiniciar y ver el servicio. |
| `instalar_servicio.sh` | Instala el servicio y los permisos, y activa «linger» para el usuario. Se corre una vez con `make instalar-servicio`. |
| `actualizar.sh` | Respalda la base, baja lo nuevo de `main`, instala, compila, migra y reinicia; si `/health` falla, regresa al código anterior. No corre si hay audios transcribiéndose. Se corre a mano (`make actualizar`), cuando Benji aprueba un despliegue. |

Vienen de `scripts/servidor/` del monitor de noticias (`monitor-noticias@7d2d1a6`), adaptados: el transcriptor corre sus procesos propios como el localizador, así que los permisos son solo del servicio, y no hay temporizador de actualización automática.

Para manejarlo después:

```bash
sudo systemctl status transcriptor
sudo systemctl restart transcriptor
make status
```
