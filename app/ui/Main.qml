import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    title: "Asistente de entrevistas"
    width: 1080
    height: 684
    minimumWidth: 740
    minimumHeight: 490
    color: "#10121a"

    required property QtObject backend
    property bool captureExclusion: true
    property string shortcutStatus: ""
    readonly property bool writing: modes.currentIndex === 0
    readonly property string audioPhase: backend.state.audioPhase
    readonly property bool listening: audioPhase === "active"
    readonly property bool audioCanStart: audioPhase === "idle" || audioPhase === "paused"
    readonly property bool audioTransition: audioPhase === "pausing" || audioPhase === "stopping"
    readonly property bool busyHere: backend.state.busy === (writing ? "writing" : "listening")
    readonly property string answerStatus: writing ? backend.state.writingStatus : backend.state.listeningStatus
    readonly property color panel: "#191c27"
    readonly property color border: "#323748"
    readonly property color primary: "#f4f5fa"
    readonly property color secondary: "#b3bbce"
    readonly property color accent: "#b9c7ff"
    font.family: "Segoe UI"
    font.pixelSize: 14
    palette.window: color
    palette.windowText: primary
    palette.base: panel
    palette.text: primary
    palette.button: "#252a3a"
    palette.buttonText: primary
    palette.highlight: accent
    palette.highlightedText: "#162244"

    function submit() {
        backend.submit(question.text)
        question.forceActiveFocus()
    }

    Shortcut {
        sequence: "Ctrl+Return"
        enabled: window.writing && sendButton.enabled && !interviewSettings.visible
        onActivated: window.submit()
    }

    InterviewSettings {
        id: interviewSettings
        objectName: "interviewSettings"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(660, window.width - 40)
        height: Math.min(612, window.height - 36)
        backend: window.backend
        secondary: window.secondary
    }

    ModelSettings {
        id: modelSettings
        objectName: "modelSettings"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(420, window.width - 40)
        backend: window.backend
    }

    component Panel: Rectangle {
        color: window.panel
        radius: 14
        border.color: window.border
    }

    component Editor: TextArea {
        padding: 2
        wrapMode: TextEdit.Wrap
        verticalAlignment: TextEdit.AlignTop
        textFormat: TextEdit.PlainText
        selectByMouse: true
        color: window.primary
        placeholderTextColor: window.secondary
        selectionColor: "#47598e"
        selectedTextColor: "#ffffff"
        background: null
        font.pixelSize: 16
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 26
        spacing: 16

        RowLayout {
            Layout.fillWidth: true
            spacing: 16

            Label {
                text: "Entrevista"
                color: window.primary
                font.pixelSize: 27
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                elide: Text.ElideRight
            }

            Rectangle {
                implicitWidth: providers.implicitWidth + 8
                implicitHeight: providers.implicitHeight + 8
                radius: 10
                color: window.panel
                border.color: window.border

                RowLayout {
                    id: providers
                    anchors.centerIn: parent
                    spacing: 3

                    Repeater {
                        model: [
                            { key: "deepseek", label: "DeepSeek" },
                            { key: "chatgpt", label: "ChatGPT" },
                            { key: "claude", label: "Claude" }
                        ]
                        delegate: ToolButton {
                            id: providerButton
                            required property var modelData
                            readonly property bool selected: window.backend.state.provider === modelData.key
                            objectName: "provider_" + modelData.key
                            text: modelData.label
                            Accessible.description: selected ? "Proveedor seleccionado" : "Proveedor de IA"
                            icon.source: "icons/" + modelData.key + ".svg"
                            icon.color: modelData.key === "chatgpt" ? window.primary : "transparent"
                            icon.width: 17
                            icon.height: 17
                            enabled: !window.backend.state.busy && !window.backend.state.validating
                                && window.audioPhase === "idle"
                            background: Rectangle {
                                radius: 7
                                color: providerButton.selected ? "#353f60"
                                    : providerButton.hovered ? "#252a3a" : "transparent"
                                border.color: providerButton.visualFocus ? window.accent : "transparent"
                            }
                            onClicked: modelSettings.choose(modelData.key, modelData.label)
                        }
                    }
                }
            }

            Button {
                objectName: "openInterviewSettings"
                text: "Configurar"
                Accessible.name: "Configurar entrevista"
                icon.source: "icons/settings.svg"
                onClicked: interviewSettings.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            TabBar {
                id: modes
                objectName: "modes"
                Layout.preferredWidth: 254
                background: Rectangle {
                    color: window.panel
                    radius: 8
                    border.color: window.border
                }
                TabButton { text: "Escritura" }
                TabButton {
                    text: "Escucha"
                    enabled: window.backend.state.audioSupported
                    Accessible.description: enabled ? "" : "Disponible en Windows"
                }
            }
            Item { Layout.fillWidth: true }
            Label {
                text: window.backend.state.model || "Seleccionar modelo"
                color: window.secondary
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 14

            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 390
                Layout.minimumWidth: 300

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 18
                    spacing: 12

                    Label {
                        text: window.writing ? "Pregunta" : "Transcripción"
                        color: window.primary
                        font.pixelSize: 18
                        font.weight: Font.DemiBold
                    }

                    StackLayout {
                        currentIndex: modes.currentIndex
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        ScrollView {
                            contentWidth: availableWidth
                            clip: true
                            Editor {
                                id: question
                                objectName: "question"
                                placeholderText: "Escribe o pega una pregunta…"
                                Accessible.name: "Pregunta"
                            }
                        }

                        ColumnLayout {
                            spacing: 8
                            ScrollView {
                                id: transcriptView
                                objectName: "transcriptView"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                contentWidth: availableWidth
                                clip: true
                                onHeightChanged: Qt.callLater(scrollToLatest)

                                function scrollToLatest() {
                                    const view = contentItem
                                    if (view)
                                        view.contentY = view.originY + Math.max(0, view.contentHeight - view.height)
                                }

                                Editor {
                                    objectName: "transcript"
                                    readOnly: true
                                    Accessible.name: "Transcripción"
                                    text: [window.backend.content.transcript, window.backend.content.preview]
                                        .filter(part => part.length > 0).join("\n\n")
                                    onTextChanged: Qt.callLater(transcriptView.scrollToLatest)
                                    placeholderText: window.listening
                                        ? "Aún no hay una intervención completa."
                                        : window.audioPhase === "paused" ? "Escucha pausada."
                                        : "Inicia la escucha del audio de Windows."
                                }
                            }

                            Label {
                                visible: window.backend.content.preview.length > 0 || window.audioPhase === "pausing"
                                text: window.audioPhase === "pausing" ? "Finalizando la intervención…"
                                    : "En vivo · consulta tras 2 s de silencio"
                                color: window.accent
                                font.pixelSize: 12
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: window.border
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        Label {
                            visible: window.writing
                            Layout.fillWidth: true
                            text: "Ctrl + Enter"
                            color: window.secondary
                            font.pixelSize: 12
                            elide: Text.ElideRight
                        }

                        Button {
                            id: sendButton
                            objectName: "sendButton"
                            visible: window.writing
                            text: "Consultar"
                            icon.source: "icons/send.svg"
                            highlighted: true
                            enabled: window.backend.state.hasKey && !window.backend.state.busy
                                     && question.text.trim().length > 0
                            onClicked: window.submit()
                        }

                        ComboBox {
                            id: language
                            objectName: "language"
                            visible: !window.writing
                            enabled: window.audioCanStart
                            Accessible.name: "Idioma del audio y de la respuesta"
                            textRole: "label"
                            valueRole: "code"
                            model: [
                                { label: "Español", code: "es" },
                                { label: "English", code: "en" },
                                { label: "Automático", code: "" }
                            ]
                            Layout.preferredWidth: 116
                        }

                        Item { visible: !window.writing; Layout.fillWidth: true }

                        Button {
                            id: listenButton
                            objectName: "listenButton"
                            visible: !window.writing
                            enabled: window.backend.state.hasKey && !window.audioTransition
                            highlighted: window.audioCanStart
                            icon.source: window.audioCanStart ? "icons/play.svg" : "icons/pause.svg"
                            text: window.audioPhase === "idle" ? "Escuchar"
                                : window.audioPhase === "paused" ? "Reanudar"
                                : window.audioPhase === "starting" ? "Iniciando…"
                                : window.audioPhase === "pausing" ? "Pausando…"
                                : window.audioPhase === "stopping" ? "Terminando…"
                                : "Pausar"
                            ToolTip.visible: hovered && window.listening
                            ToolTip.text: "Pausa la captura y envía la intervención actual a " + window.backend.state.providerName + "."
                            onClicked: window.backend.toggleAudio(language.currentValue)
                        }

                        Button {
                            objectName: "stopAudioButton"
                            visible: !window.writing
                            enabled: window.audioPhase !== "idle" && window.audioPhase !== "stopping"
                            icon.source: "icons/stop.svg"
                            Layout.preferredWidth: 36
                            Accessible.name: "Terminar sesión y borrar su historial"
                            ToolTip.visible: hovered || activeFocus
                            ToolTip.delay: 350
                            ToolTip.text: Accessible.name
                            onClicked: window.backend.stopAudio()
                        }
                    }
                }
            }

            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 670
                Layout.minimumWidth: 300
                border.color: "#475477"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 18
                    spacing: 12

                    RowLayout {
                        Layout.fillWidth: true

                        Label {
                            text: "Respuesta para decir"
                            color: window.primary
                            font.pixelSize: 18
                            font.weight: Font.DemiBold
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }

                        Button {
                            objectName: "copyAnswer"
                            text: copyFeedback.running ? "Copiada" : "Copiar"
                            icon.source: "icons/copy.svg"
                            enabled: answer.length > 0 && !window.busyHere
                            onClicked: {
                                window.backend.copyAnswer(answer.getText(0, answer.length))
                                copyFeedback.restart()
                            }
                            Timer { id: copyFeedback; interval: 1600 }
                        }
                    }

                    Rectangle {
                        visible: !window.writing && topic.text.length > 0
                        Layout.fillWidth: true
                        implicitHeight: topic.implicitHeight + 16
                        color: "#222838"
                        radius: 7

                        Label {
                            id: topic
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            text: window.backend.state.spokenTopic
                                ? "Sobre: " + window.backend.state.spokenTopic : ""
                            color: window.secondary
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                    }

                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        contentWidth: availableWidth
                        clip: true

                        Flickable {
                            contentHeight: answer.height

                            Editor {
                                id: answer
                                objectName: "answer"
                                width: parent.width
                                height: implicitHeight
                                font.pixelSize: 18
                                readOnly: true
                                Accessible.name: "Respuesta para decir"
                                textFormat: TextEdit.RichText
                                readonly property string markdown: window.writing
                                    ? window.backend.content.writing : window.backend.content.listening
                                text: window.backend.formatAnswer(markdown)
                                onMarkdownChanged: copyFeedback.stop()
                                placeholderText: window.busyHere ? "Preparando qué decir…"
                                    : window.writing ? "Consulta una pregunta para ver la respuesta."
                                    : window.listening ? "Esperando una intervención completa…"
                                    : window.audioPhase === "paused" ? "Reanuda Escucha para continuar."
                                    : "Inicia Escucha para recibir una respuesta aquí."
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: window.border
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.minimumHeight: sendButton.implicitHeight
                        spacing: 8

                        BusyIndicator {
                            running: window.busyHere
                            visible: running
                            Layout.preferredWidth: 19
                            Layout.preferredHeight: 19
                        }

                        Label {
                            Layout.fillWidth: true
                            text: window.answerStatus === "Respuesta completa."
                                  ? "Lista para decir" : window.answerStatus
                            color: window.secondary
                            font.pixelSize: 12
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                    }
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: !window.captureExclusion
            text: "La ventana puede verse al compartir toda la pantalla."
            color: "#f6c585"
            wrapMode: Text.Wrap
            ToolTip.visible: warningHover.hovered && window.shortcutStatus.length > 0
            ToolTip.text: window.shortcutStatus
            HoverHandler { id: warningHover }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: !window.writing || !window.backend.state.hasKey

            Rectangle {
                width: 7
                height: 7
                radius: width / 2
                color: !window.backend.state.hasKey ? "#f6c585"
                    : window.listening ? window.accent : window.secondary
            }

            Label {
                Layout.fillWidth: true
                text: window.backend.state.hasKey ? window.backend.state.audioStatus
                    : window.backend.state.modelError || "Elige un proveedor para configurar su clave y modelo."
                color: window.secondary
                font.pixelSize: 13
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
            }
        }
    }
}
