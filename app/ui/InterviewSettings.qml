import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs as Platform
import QtQuick.Layouts

Dialog {
    id: settings
    required property QtObject backend
    property color secondary: "#a3b7b9"
    title: "Configurar entrevista"
    modal: true
    closePolicy: Popup.NoAutoClose
    padding: 20

    onOpened: {
        prompt.text = backend.settings.prompt
        notes.text = backend.settings.notes
        language.currentIndex = language.indexOfValue(backend.settings.language)
    }
    onAccepted: backend.saveSettings(prompt.text, language.currentValue, notes.text)

    Platform.FileDialog {
        id: pdfDialog
        title: "Adjuntar PDF de referencia"
        nameFilters: ["PDF (*.pdf)"]
        onAccepted: settings.backend.attachPdf(selectedFile)
    }

    contentItem: ScrollView {
        id: settingsView
        contentWidth: availableWidth
        contentHeight: fields.implicitHeight
        clip: true

        ColumnLayout {
            id: fields
            width: settingsView.availableWidth
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                Label {
                    text: "Prompt base"
                    font.bold: true
                    Layout.fillWidth: true
                }
                Button {
                    text: "Restaurar"
                    onClicked: prompt.text = settings.backend.settings.defaultPrompt
                }
            }

            TextArea {
                id: prompt
                objectName: "promptEditor"
                Layout.fillWidth: true
                Layout.minimumHeight: 140
                Layout.preferredHeight: contentHeight + topPadding + bottomPadding
                Accessible.name: "Prompt base"
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
                verticalAlignment: TextEdit.AlignTop

                onCursorRectangleChanged: if (activeFocus) Qt.callLater(revealCursor)

                function revealCursor() {
                    if (!activeFocus)
                        return
                    const view = settingsView.contentItem
                    const top = y + cursorRectangle.y - topPadding
                    const bottom = y + cursorRectangle.y + cursorRectangle.height + bottomPadding
                    if (top < view.contentY)
                        view.contentY = Math.max(0, top)
                    else if (bottom > view.contentY + view.height)
                        view.contentY = Math.min(view.contentHeight - view.height, bottom - view.height)
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Label {
                    text: "Idioma de respuesta"
                    Layout.fillWidth: true
                }
                ComboBox {
                    id: language
                    objectName: "answerLanguage"
                    Accessible.name: "Idioma de respuesta"
                    Layout.preferredWidth: 208
                    textRole: "label"
                    valueRole: "code"
                    model: [
                        { label: "Idioma de la pregunta", code: "auto" },
                        { label: "Español", code: "es" },
                        { label: "English", code: "en" }
                    ]
                }
            }

            Label {
                Layout.fillWidth: true
                text: "En Escucha, elegir Español o English también fija el idioma de la respuesta."
                wrapMode: Text.Wrap
                color: settings.secondary
                font.pixelSize: 12
            }

            Label { text: "Notas de referencia"; font.bold: true }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 95
                contentWidth: availableWidth
                clip: true
                TextArea {
                    id: notes
                    objectName: "notesEditor"
                    Accessible.name: "Notas de referencia"
                    placeholderText: "Pega tu experiencia, la descripción del puesto o datos del proyecto…"
                    wrapMode: TextEdit.Wrap
                    textFormat: TextEdit.PlainText
                    verticalAlignment: TextEdit.AlignTop
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Button {
                    text: settings.backend.settings.pdfName ? "Cambiar PDF" : "Adjuntar PDF"
                    enabled: !settings.backend.settings.pdfBusy
                    onClicked: pdfDialog.open()
                }
                Label {
                    Layout.fillWidth: true
                    text: settings.backend.settings.pdfName || "Sin PDF"
                    elide: Text.ElideMiddle
                    color: settings.secondary
                    textFormat: Text.PlainText
                }
                Button {
                    text: "Quitar"
                    visible: settings.backend.settings.pdfName.length > 0
                    enabled: !settings.backend.settings.pdfBusy
                    onClicked: settings.backend.removePdf()
                }
            }

            Label {
                Layout.fillWidth: true
                visible: text.length > 0
                text: settings.backend.settings.pdfStatus
                wrapMode: Text.Wrap
                color: settings.secondary
                textFormat: Text.PlainText
            }
            Label {
                Layout.fillWidth: true
                text: "Al consultar, las notas y el texto del PDF se envían al proveedor seleccionado."
                wrapMode: Text.Wrap
                color: settings.secondary
                font.pixelSize: 12
            }
        }
    }

    footer: DialogButtonBox {
        Button {
            objectName: "saveInterviewSettings"
            text: "Guardar y cerrar"
            highlighted: true
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
        onAccepted: settings.accept()
    }
}
