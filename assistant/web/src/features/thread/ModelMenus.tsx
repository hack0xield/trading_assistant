// The composer's model and effort (`A1-settings` AC-20–AC-27; artboards ComposerStates,
// ComposerPhone): two menus on desktop, one button and a bottom sheet on phones. The choice is the
// trader's, kept by the service, and saved as soon as it is made.

import { Menu } from "@base-ui/react/menu";
import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import { ChevronDownIcon, XIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "#components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetTitle, SheetTrigger } from "#components/ui/sheet";
import { ToggleGroup, ToggleGroupItem } from "#components/ui/toggle-group";
import { useModels, useSaveModelChoice } from "../../api/client";
import type { Models, OfferedModel } from "../../api/types";

const APPLIES = "Applies to your next messages";
const HIGHER = "Higher effort thinks longer and costs more.";

const capitalized = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

const Chevron = () => <ChevronDownIcon aria-hidden="true" className="text-muted-foreground" />;

type Option = { value: string; label: string; isDefault: boolean; id?: string };

type ChoiceMenuProps = {
  /** The trigger's accessible name. */
  name: string;
  trigger: ReactNode;
  head: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
  foot: string;
  width: string;
};

function ChoiceMenu(props: ChoiceMenuProps) {
  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label={props.name}
        render={<Button variant="ghost" size="sm" className="font-normal text-[13px]" />}
      >
        {props.trigger}
        <Chevron />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner side="top" align="start" sideOffset={8} className="z-50">
          <Menu.Popup
            className={`${props.width} max-w-[var(--available-width)] rounded-md border border-border-strong bg-surface p-1 shadow-md outline-none`}
          >
            <Menu.Group>
              <Menu.GroupLabel className="px-2 pt-1.5 pb-1 type-label text-muted-foreground">
                {props.head}
              </Menu.GroupLabel>
              <Menu.RadioGroup value={props.value} onValueChange={props.onChange}>
                {props.options.map((option) => (
                  <Menu.RadioItem
                    key={option.value}
                    value={option.value}
                    closeOnClick
                    className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 outline-none data-checked:bg-surface-2 data-checked:font-medium data-highlighted:bg-surface-2"
                  >
                    <span aria-hidden="true" className="w-3.5">
                      {option.value === props.value && "✓"}
                    </span>
                    <span>{option.label}</span>
                    {option.isDefault && (
                      <span className="text-xs font-normal text-muted-foreground">default</span>
                    )}
                    {option.id && (
                      <span
                        className="ml-auto pl-2 font-mono type-caption text-muted-foreground"
                        translate="no"
                      >
                        {option.id}
                      </span>
                    )}
                  </Menu.RadioItem>
                ))}
              </Menu.RadioGroup>
            </Menu.Group>
            <p className="mt-1 border-t px-2 pt-1.5 pb-1 type-caption text-muted-foreground">
              {props.foot}
            </p>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

type PickerProps = {
  data: Models;
  chosen: OfferedModel;
  onModel: (id: string) => void;
  onEffort: (effort: string) => void;
};

function PhoneSheet({ data, chosen, onModel, onEffort }: PickerProps) {
  const { effort } = data.choice;
  return (
    <Sheet>
      <SheetTrigger
        render={<Button variant="ghost" className="h-11 min-w-0 text-[15px] font-normal" />}
      >
        <span className="truncate">{effort ? `${chosen.name} · ${effort}` : chosen.name}</span>
        <Chevron />
      </SheetTrigger>
      <SheetContent
        side="bottom"
        showCloseButton={false}
        className="max-h-[90dvh] gap-3 overflow-y-auto overscroll-contain rounded-t-md bg-background px-3 pt-2 pb-5 text-[15px]"
      >
        <div className="flex items-center gap-2">
          <SheetTitle className="flex-1 pl-1 type-title">Model and effort</SheetTitle>
          <SheetClose render={<Button variant="ghost" className="size-11" />}>
            <XIcon aria-hidden="true" />
            <span className="sr-only">Close</span>
          </SheetClose>
        </div>
        <div className="flex flex-col gap-1">
          <p id="sheet-model" className="px-1 type-label text-muted-foreground">
            Model
          </p>
          <RadioGroup
            aria-labelledby="sheet-model"
            value={chosen.id}
            onValueChange={(value) => onModel(value as string)}
            className="flex flex-col gap-0.5"
          >
            {data.models.map((model) => (
              <Radio.Root
                key={model.id}
                value={model.id}
                nativeButton
                render={<button type="button" />}
                className="flex h-11 items-center gap-2.5 rounded-md px-3 text-left data-checked:bg-surface-2 data-checked:font-medium"
              >
                <span aria-hidden="true" className="w-4">
                  {model.id === chosen.id && "✓"}
                </span>
                <span>{model.name}</span>
                {model.id === data.default_model && (
                  <span className="text-[13px] font-normal text-muted-foreground">default</span>
                )}
              </Radio.Root>
            ))}
          </RadioGroup>
        </div>
        {effort && (
          <div className="flex flex-col gap-1.5">
            <p id="sheet-effort" className="px-1 type-label text-muted-foreground">
              Effort · the levels {chosen.name} supports
            </p>
            <ToggleGroup
              aria-labelledby="sheet-effort"
              variant="outline"
              spacing={0}
              className="w-full"
              value={[effort]}
              // Pressing the pressed one would leave none: one is always chosen.
              onValueChange={(pressed) => pressed[0] && onEffort(pressed[0] as string)}
            >
              {chosen.efforts.map((level) => (
                <ToggleGroupItem
                  key={level}
                  value={level}
                  aria-label={level}
                  className="h-11 flex-1 px-1 text-[15px] aria-pressed:bg-primary aria-pressed:text-primary-foreground"
                >
                  {capitalized(level)}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
          </div>
        )}
        <p className="px-1 text-[13px] text-muted-foreground">
          {effort &&
            data.default_effort &&
            `${capitalized(data.default_effort)} is the default. ${HIGHER} `}
          {APPLIES}, until you change it.
        </p>
      </SheetContent>
    </Sheet>
  );
}

/** Nothing until the offered models are read: a message then goes with the trader's saved choice. */
export function ModelMenus() {
  const { data } = useModels();
  const save = useSaveModelChoice();
  const chosen = data?.models?.find((model) => model.id === data.choice.model);
  if (!data || !chosen) return null;
  const { effort } = data.choice;

  /** The effort stays where the new model has it, else the default one. */
  const onModel = (id: string) => {
    const levels = data.models.find((model) => model.id === id)?.efforts ?? [];
    const kept = [effort, data.default_effort].find((level) => level && levels.includes(level));
    save.mutate({ model: id, effort: kept ?? levels[0] ?? null });
  };
  const onEffort = (level: string) => save.mutate({ model: chosen.id, effort: level });

  return (
    <>
      <div className="flex min-w-0 items-center gap-0.5 max-md:hidden">
        <ChoiceMenu
          name={`Model: ${chosen.name}`}
          trigger={chosen.name}
          head="Model"
          value={chosen.id}
          options={data.models.map((model) => ({
            value: model.id,
            label: model.name,
            isDefault: model.id === data.default_model,
            id: model.id,
          }))}
          onChange={onModel}
          foot={`${APPLIES}, until you change it.`}
          width="w-80"
        />
        {effort && (
          <ChoiceMenu
            name={`Effort: ${effort}`}
            trigger={
              <>
                <span className="text-muted-foreground">Effort</span> {effort}
              </>
            }
            head={`Effort · the levels ${chosen.name} supports`}
            value={effort}
            options={chosen.efforts.map((level) => ({
              value: level,
              label: level,
              isDefault: level === data.default_effort,
            }))}
            onChange={onEffort}
            foot={`${HIGHER} ${APPLIES}.`}
            width="w-65"
          />
        )}
      </div>
      <div className="flex min-w-0 md:hidden">
        <PhoneSheet data={data} chosen={chosen} onModel={onModel} onEffort={onEffort} />
      </div>
      {save.isError && (
        <p role="alert" className="self-center px-2 text-xs text-error">
          ✕ Could not save the choice. Try again.
        </p>
      )}
    </>
  );
}
