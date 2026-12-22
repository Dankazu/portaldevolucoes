from django import forms
from .models import Devolucao


class PorUsuarioMixin:
    """Formulários que recebem user=... e limitam as listas à visão de loja."""

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        from .acesso import devolucoes_visiveis, lojas_visiveis

        if "loja" in self.fields:
            self.fields["loja"].queryset = lojas_visiveis(user)
            # portal.js põe uma caixa de busca (número ou parte do nome).
            self.fields["loja"].widget.attrs["data-busca"] = "Buscar loja pelo número ou nome"

        if "devolucao" in self.fields:
            self.fields["devolucao"].queryset = (
                devolucoes_visiveis(user).order_by("-id")
            )


class DevolucaoForm(PorUsuarioMixin, forms.ModelForm):

    data_solicitacao = forms.DateField(
        widget=forms.DateInput(
            attrs={"type": "date"}
        )
    )

    class Meta:

        model = Devolucao

        fields = [
            "tipo",
            "loja",
            "data_solicitacao",
            "motivo",
        ]


class ImportarDevolucaoForm(forms.Form):

    arquivo = forms.FileField(
        label="Planilha de Devolução"
    )


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):

    widget = MultipleFileInput

    def clean(self, data, initial=None):

        if isinstance(data, (list, tuple)):
            return data

        return [data]


class ImportarXMLForm(PorUsuarioMixin, forms.Form):

    devolucao = forms.ModelChoiceField(
        queryset=Devolucao.objects.none(),
        label="Devolução"
    )

    arquivos_xml = MultipleFileField(
        label="XMLs de Origem"
    )

class ImportarXMLDevolucaoForm(forms.Form):

    arquivos_xml = MultipleFileField(
        label="XMLs de Origem"
    )

class AnaliseDivergenciaForm(PorUsuarioMixin, forms.Form):

    devolucao = forms.ModelChoiceField(
        queryset=Devolucao.objects.none(),
        label="Devolução"
    )

class ImportarProdutosForm(forms.Form):

    arquivo = forms.FileField(
        label="Base de Produtos"
    )

from .models import SolicitacaoDevolucao


class SolicitacaoDevolucaoForm(PorUsuarioMixin, forms.ModelForm):

    class Meta:

        model = SolicitacaoDevolucao

        fields = [

            "loja",

            "motivo",

            "observacao"
        ]

class ItemSolicitacaoForm(forms.Form):

    ean = forms.CharField(
        label="EAN",
        max_length=20
    )


class FotoItemForm(forms.Form):

    foto = forms.ImageField(
        error_messages={
            "required": "Selecione uma foto.",
            "invalid_image": "O arquivo enviado não é uma imagem válida.",
            "invalid_extension": "Envie uma imagem JPG ou PNG.",
        }
    )


class VersaoRegraForm(forms.Form):

    titulo = forms.CharField(
        label="Resumo da alteração",
        max_length=200
    )

    testes = forms.CharField(
        label="O que mudou e como testar",
        required=False,
        help_text=(
            "Uma alteração por bloco, com uma linha em branco entre elas."
        ),
        widget=forms.Textarea(attrs={
            "rows": 10,
            "placeholder": (
                "[Alterado] Nome da alteração\n"
                "Antes: como funcionava\n"
                "Agora: como funciona\n"
                "Onde testar: Nome da tela | /solicitacoes/nova/\n"
                "1. Primeiro passo\n"
                "2. Resultado esperado: o que deve acontecer"
            ),
        })
    )

    arquivo = forms.FileField(
        label="Word atualizado (opcional, substitui o texto abaixo)",
        required=False,
        widget=forms.FileInput(attrs={"accept": ".docx"})
    )

    texto = forms.CharField(
        label="Texto das regras",
        required=False,
        widget=forms.Textarea(attrs={"rows": 24})
    )

    base = forms.IntegerField(
        widget=forms.HiddenInput
    )


class ResultadoTesteForm(forms.Form):

    resultado = forms.ChoiceField(
        choices=[("sim", "Funcionou"), ("nao", "Não funcionou")]
    )

    observacao = forms.CharField(
        required=False,
        max_length=2000
    )

    def clean(self):

        dados = super().clean()

        if (
            dados.get("resultado") == "nao"
            and not dados.get("observacao")
        ):
            raise forms.ValidationError(
                "Descreva o que não funcionou."
            )

        return dados
