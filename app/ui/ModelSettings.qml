import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property QtObject backend
    property string provider: ""
    property bool savedKey: false
    property string errorMessage: ""
    property bool submitted: false
    readonly property bool validating: backend.state.validating
    modal: true
    closePolicy: validating ? Popup.NoAutoClose : Popup.CloseOnEscape
    padding: 20

    function choose(key, label) {
        const options = backend.modelOptions(key)
        provider = key
        title = "Configurar " + label
        savedKey = options.savedKey
        errorMessage = options.error || ""
        submitted = false
        models.model = options.models
        models.currentIndex = options.models.indexOf(options.model)
        efforts.currentIndex = Math.max(0, efforts.indexOfValue(options.effort))
        open()
    }

    onOpened: if (!savedKey) apiKey.forceActiveFocus()
    onClosed: {
        apiKey.clear()
        submitted = false
    }

    Connections {
        target: dialog.backend
        function onStateChanged() {
            if (!dialog.submitted || dialog.validating)
                return
            dialog.submitted = false
            if (dialog.backend.state.hasKey)
                dialog.accept()
            else
                dialog.errorMessage = dialog.backend.state.modelError
        }
    }

    contentItem: ColumnLayout {
        spacing: 9

        Label { text: "Clave API"; font.bold: true }
        TextField {
            id: apiKey
            objectName: "modelApiKey"
            Accessible.name: "Clave API"
            Layout.fillWidth: true
            echoMode: TextInput.Password
            inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
            enabled: !dialog.validating
            placeholderText: dialog.savedKey ? "Usar clave guardada" : "Pega la clave del proveedor"
            onAccepted: if (verify.enabled) verify.clicked()
        }

        Label { text: "Modelo"; font.bold: true }
        ComboBox {
            id: models
            objectName: "modelChoice"
            Accessible.name: "Modelo"
            Layout.fillWidth: true
            enabled: !dialog.validating
        }

        Label { text: "Intensidad de razonamiento"; font.bold: true }
        ComboBox {
            id: efforts
            objectName: "modelEffort"
            Accessible.name: "Intensidad de razonamiento"
            Layout.fillWidth: true
            enabled: !dialog.validating
            textRole: "label"
            valueRole: "value"
            model: [
                { label: "Baja · más rápida", value: "low" },
                { label: "Media", value: "medium" },
                { label: "Alta · más tiempo de respuesta", value: "high" }
            ]
        }

        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            color: dialog.errorMessage ? "#ffb7ac" : "#b3bbce"
            text: dialog.validating ? "Esperando la respuesta de prueba…"
                : dialog.errorMessage || "Se enviará una consulta breve para verificar el modelo."
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            Button {
                text: "Cancelar"
                enabled: !dialog.validating
                onClicked: dialog.reject()
            }
            Button {
                id: verify
                objectName: "verifyModel"
                text: "Verificar y activar"
                highlighted: true
                enabled: !dialog.validating && (dialog.savedKey || apiKey.text.trim().length > 0)
                onClicked: {
                    dialog.errorMessage = ""
                    dialog.submitted = true
                    dialog.backend.validateModel(dialog.provider, models.currentText, efforts.currentValue, apiKey.text)
                }
            }
        }
    }
}
