Scriptname SNTB_PlayerAlias extends ReferenceAlias

SNTB_Controller Property Controller Auto

Event OnInit()
    If Controller
        Controller.InitializeBridge()
    EndIf
EndEvent

Event OnPlayerLoadGame()
    If Controller
        Controller.InitializeBridge()
    EndIf
EndEvent
