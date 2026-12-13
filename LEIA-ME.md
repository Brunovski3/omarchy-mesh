# Omarchy Mesh 1.5.1

[Read in English](README.md)

No PC e no notebook, extraia o pacote e abra um terminal dentro da pasta extraída.

```sh
bash install.sh
```

O instalador mantém uma conexão já configurada. Na primeira instalação, escolha uma das opções nos dois computadores.

- **Rede local** funciona quando os dois estão no mesmo Wi-Fi ou na mesma rede por cabo. Digite o IP mostrado no outro computador. Não precisa de conta.
- **Tailscale** conecta computadores em redes diferentes. Entre na mesma rede privada nos dois e escolha a outra máquina.

O instalador pode pedir sua senha para instalar programas. Se instalou o plugin pelo Git usando o Omarchy, abra **Telas → Instalar e conectar** e use o próprio Omarchy para atualizar.

Abra o Lan Mouse nos dois computadores, confira as impressões digitais, autorize o par, salve e feche o aplicativo. Ligue o KVM no painel. Para compartilhar arquivos e textos, pareie os dispositivos no KDE Connect. Evite copiar senhas com a sincronização de texto ligada.

Em **Telas**, arraste os monitores. Para sincronizar as posições, use o Syncthing nos dois computadores e compartilhe a pasta dedicada `~/MeshSync` só entre dispositivos confiáveis. Se você já usa `~/Work` com o Syncthing, o Mesh mantém essa opção quando a pasta dedicada não existe. Sem uma pasta compartilhada, configure as bordas opostas manualmente.

Escolha uma das seis cores em **Telas**, abra a paleta para personalizar ou clique em **Tema** para seguir o Omarchy. A preferência fica neste computador.

Instale a 1.5.0 manualmente nos dois lados para ativar as assinaturas ML-DSA-65. A chave Ed25519 anterior dá lugar a uma nova chave, com impressão digital SHA-384. Compare a chave exibida no computador de origem com a chave recebida antes de aceitar. Os detalhes de assinatura, permissões, recursos opcionais do agente e remoção estão no [guia completo](README.md).
