extends Control


@onready var scene_to_load = "res://main.tscn"

@onready var username_field = $PanelContainer/VBoxContainer/VBoxContainer/Username
@onready var password_field = $PanelContainer/VBoxContainer/VBoxContainer/Password
@onready var email_field = $PanelContainer/VBoxContainer/VBoxContainer/Email

var username = ""

func _ready() -> void:
	if SessionManager.token != "":
		var respuesta : Array[Variant] = await SessionManager.check_session()
		if respuesta[0] == true:
			username = str(respuesta[1])
			get_tree().change_scene_to_file(scene_to_load)


func _on_log_in_button_up() -> void:
	var user_text : String = username_field.text.strip_edges()
	var pass_text : String = password_field.text
	if user_text == "" || pass_text == "":
		print("Los campos estan vacios")
	else:
		if await SessionManager.login(user_text, pass_text):
			get_tree().change_scene_to_file(scene_to_load)
		else:
			print("Fallo inicio de sesión: " + SessionManager.last_error)


func _on_sign_in_button_up() -> void:
	var user_text : String = username_field.text.strip_edges()
	var pass_text : String = password_field.text
	var email_text : String = email_field.text.strip_edges()
	if user_text == "" || pass_text == "":
		print("Los campos estan vacios")
	else:
		if await SessionManager.signin(user_text, pass_text, email_text):
			get_tree().change_scene_to_file(scene_to_load)
		else:
			print("Fallo registro: " + SessionManager.last_error)
