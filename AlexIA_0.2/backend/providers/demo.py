def generate_reply(message: str) -> str:
    preview = message.strip()
    if len(preview) > 500:
        preview = preview[:500] + "..."
    return (
        "Esta é uma resposta do modo DEMONSTRAÇÃO da AlexIA 0.2. "
        "Ainda não há um modelo de linguagem conectado.\n\n"
        f"Recebi sua mensagem: “{preview}”\n\n"
        "A próxima etapa será conectar um modelo local e, depois, provedores online opcionais. "
        "Nenhum conteúdo foi enviado a serviços externos."
    )
