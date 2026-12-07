extends Control


@onready var scene_to_load = "res://main.tscn"

@onready var username_field = $PanelContainer/VBoxContainer/VBoxContainer/Username
@onready var password_field = $PanelContainer/VBoxContainer/VBoxContainer/Password
@onready var email_field = $PanelContainer/VBoxContainer/VBoxContainer/Email

var username = ""

func _ready() -> void:
	await SessionManager.connection()
	var respuesta : Array[Variant] = await SessionManager.check_session()
	if respuesta[0] == true:
		get_tree().change_scene_to_file(scene_to_load)
		username = respuesta[1]
		#cargamos el mundo
	


func _on_log_in_button_up() -> void:
	if username_field.text == "" || password_field.text == "":
		print("Los campos estan vacios")
	else:
		if await SessionManager.login(username_field.text,password_field.text):
			get_tree().change_scene_to_file(scene_to_load)
		else:
			print("Fallo inicio de sesión")


func _on_sign_in_button_up() -> void:
	if username_field.text == "" || password_field.text == "":
		print("Los campos estan vacios")
	else:
		if await SessionManager.signin(username_field.text,password_field.text,email_field.text):
			get_tree().change_scene_to_file(scene_to_load)
		else:
			print("Fallo registro")
