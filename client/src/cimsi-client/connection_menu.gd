extends Control


@onready var scene_to_load = "res://main.tscn"

@onready var username_field = $PanelContainer/VBoxContainer/VBoxContainer/Username
@onready var password_field = $PanelContainer/VBoxContainer/VBoxContainer/Password

func _ready() -> void:
	if SessionManager.check_session():
		get_tree().change_scene_to_file(scene_to_load)
		#cargamos el mundo
	


func _on_log_in_button_up() -> void:
	if username_field != "" && password_field != "":
		print("Los campos estan vacios")
	else:
		SessionManager.login(username_field.text,password_field.text)

func _on_sign_in_button_up() -> void:
	if username_field != "" && password_field != "":
		print("Los campos estan vacios")
	else:
		SessionManager.signin(username_field.text,password_field.text)
