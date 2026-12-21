from django import forms
from .models import Devolucao


class DevolucaoForm(forms.ModelForm):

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


class ImportarXMLForm(forms.Form):

    devolucao = forms.ModelChoiceField(
        queryset=Devolucao.objects.all().order_by("-id"),
        label="Devolução"
    )

    arquivos_xml = MultipleFileField(
        label="XMLs de Origem"
    )

class ImportarXMLDevolucaoForm(forms.Form):

    arquivos_xml = MultipleFileField(
        label="XMLs de Origem"
    )

class AnaliseDivergenciaForm(forms.Form):

    devolucao = forms.ModelChoiceField(
        queryset=Devolucao.objects.all().order_by("-id"),
        label="Devolução"
    )

class ImportarProdutosForm(forms.Form):

    arquivo = forms.FileField(
        label="Base de Produtos"
    )

from .models import SolicitacaoDevolucao


class SolicitacaoDevolucaoForm(forms.ModelForm):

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

