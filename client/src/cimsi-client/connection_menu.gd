extends Control

const ESCENA_JUEGO := "res://main.tscn"

@onready var username_field: LineEdit = $PanelContainer/VBoxContainer/VBoxContainer/Username
@onready var password_field: LineEdit = $PanelContainer/VBoxContainer/VBoxContainer/Password
@onready var email_field: LineEdit = $PanelContainer/VBoxContainer/VBoxContainer/Email

var autenticando := false


func _ready() -> void:
    var respuesta := await SessionManager.check_session()
    if respuesta[0]:
        get_tree().call_deferred("change_scene_to_file", ESCENA_JUEGO)


func _on_log_in_button_up() -> void:
    await _autenticar(false)


func _on_sign_in_button_up() -> void:
    await _autenticar(true)


func _autenticar(registrar: bool) -> void:
    if autenticando:
        return
    var usuario := username_field.text.strip_edges()
    var clave := password_field.text
    if usuario.is_empty() or clave.is_empty():
        print("Introduce el usuario y la contraseña")
        return

    autenticando = true
    var exito: bool
    if registrar:
        exito = await SessionManager.signin(usuario, clave, email_field.text.strip_edges())
    else:
        exito = await SessionManager.login(usuario, clave)
    autenticando = false

    if exito:
        get_tree().change_scene_to_file(ESCENA_JUEGO)