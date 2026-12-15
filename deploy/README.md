# Deploy de Demeter

## Oracle Cloud Always Free (producción: demeter.errantes.online)

1. Crear una instancia **VM.Standard.A1.Flex** (Ampere, ARM) con **Ubuntu 24.04**, 2 OCPU y 12 GB (entra en Always Free).
2. En *Initialization script* pegar `deploy/oracle-cloud-init.sh` (con la `ANTHROPIC_API_KEY` completada).
3. En la VCN de la instancia, *Security List* → agregar reglas de ingreso TCP 80 y 443 desde `0.0.0.0/0`.
4. En el DNS de errantes.online (DonWeb): registro **A** `demeter` → IP pública de la instancia.
5. A los ~5 minutos Caddy saca el certificado y la app queda en https://demeter.errantes.online.

Los ensayos se guardan en `/opt/demeter/storage/` y sobreviven a reinicios.

### Actualizar

```bash
ssh ubuntu@<ip>
cd /opt/demeter && git pull && docker compose up -d --build
```

### Ver logs

```bash
cd /opt/demeter && docker compose logs -f app
```

## Render (alternativa)

`render.yaml` define el servicio gratuito. Se duerme a los 15 min sin tráfico.
