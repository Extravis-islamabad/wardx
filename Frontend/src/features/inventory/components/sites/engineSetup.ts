import type { EngineSetup } from '@/services/inventory-services';

/** Run on the engine's machine: makes its key pair and shows the half that PAMX has to know. */
export const MAKE_KEY = `sudo useradd --system --home-dir /etc/pamx-engine --shell /usr/sbin/nologin pamx-engine
sudo install -d -o pamx-engine -g pamx-engine -m 700 /etc/pamx-engine
sudo -u pamx-engine ssh-keygen -q -t ed25519 -N "" -C "pamx-engine@$(hostname)" -f /etc/pamx-engine/key
sudo cat /etc/pamx-engine/key.pub`;

/** Run after registering: dials in to the gateway, and again whenever the connection ends. */
export const startEngine = ({ login, host, port, known_host }: EngineSetup) => `sudo tee /etc/pamx-engine/known_hosts > /dev/null <<'EOF'
${known_host ?? ''}
EOF
sudo tee /etc/systemd/system/pamx-engine.service > /dev/null <<'EOF'
[Unit]
Description=PAMX engine
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
User=pamx-engine
ExecStart=/usr/bin/ssh -N -T -F none -i /etc/pamx-engine/key -p ${port} -l ${login} -R 1080 \\
  -o UserKnownHostsFile=/etc/pamx-engine/known_hosts -o StrictHostKeyChecking=yes \\
  -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes \\
  -o ServerAliveInterval=15 -o ServerAliveCountMax=3 ${host}
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now pamx-engine`;
