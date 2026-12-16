def generate_reply(message: str) -> str:
    preview = message.strip()
    if len(preview) > 500:
        preview = preview[:500] + "..."
    return (
        "Esta é uma resposta do modo DEMONSTRAÇÃO da AlexIA 0.3. "
        "O provedor selecionado ainda não está usando um modelo real.\n\n"
        f"Recebi sua mensagem: “{preview}”\n\n"
        "Selecione Modelo local (llama.cpp) nas configurações depois de instalar o motor e o modelo."
    )
